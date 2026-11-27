"""Windows user settings, secret storage and child-process lifetime."""
import ctypes as ct
from ctypes import wintypes as wt
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import tempfile
import winreg


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class Blob(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]


def crypt(data, protect):
    buf = ct.create_string_buffer(data)
    source = Blob(len(data), ct.cast(buf, ct.c_void_p))
    result = Blob()
    fn = ct.windll.crypt32.CryptProtectData if protect else ct.windll.crypt32.CryptUnprotectData
    if not fn(ct.byref(source), None, None, None, None, 1, ct.byref(result)):
        raise OSError("Windows 无法处理当前用户的加密数据。")
    try:
        return ct.string_at(result.data, result.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(result.data))


class InstanceLock:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        self.stream = (directory / "instance.lock").open("a+b")
        self.stream.seek(0)
        try:
            msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self.stream.close()
            raise ValueError("渡线已经打开，请切换到已有窗口。") from None

    def close(self):
        self.stream.close()


class Limits(ct.Structure):
    _fields_ = [("per_process", ct.c_longlong), ("per_job", ct.c_longlong),
                ("flags", wt.DWORD), ("minimum", ct.c_size_t), ("maximum", ct.c_size_t),
                ("process_limit", wt.DWORD), ("affinity", ct.c_size_t),
                ("priority", wt.DWORD), ("scheduling", wt.DWORD)]


class ExtendedLimits(ct.Structure):
    _fields_ = [("basic", Limits), ("io", ct.c_ulonglong * 6),
                ("memory", ct.c_size_t * 4)]


class ChildJob:
    def __init__(self, process):
        kernel = ct.windll.kernel32
        kernel.CreateJobObjectW.restype = wt.HANDLE
        handle = kernel.CreateJobObjectW(None, None)
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not handle:
            raise OSError("无法创建内核进程作业。")
        self.handle = wt.HANDLE(handle)
        if not (kernel.SetInformationJobObject(self.handle, 9, ct.byref(limits), ct.sizeof(limits))
                and kernel.AssignProcessToJobObject(self.handle, wt.HANDLE(int(process._handle)))):
            self.close()
            raise OSError("Windows 未允许绑定子进程生命周期。")

    def close(self):
        if self.handle:
            ct.windll.kernel32.CloseHandle(self.handle)
            self.handle = None


def routes():
    script = """[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $ErrorActionPreference='SilentlyContinue'
    $rows=foreach($addr in '1.1.1.1','2606:4700:4700::1111'){
      $r=Find-NetRoute -RemoteIPAddress $addr | Where-Object {$_.PSObject.Properties.Name -contains 'DestinationPrefix'} | Select-Object -First 1
      [pscustomobject]@{address=$addr;interface=[string]$r.InterfaceAlias;prefix=[string]$r.DestinationPrefix}
    }; ConvertTo-Json -Compress -InputObject @($rows)"""
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise OSError("Windows 路由查询失败。")
    return json.loads(proc.stdout.decode("utf-8-sig"))


class SystemProxy:
    key = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

    def __init__(self, directory, key=None):
        self.journal = directory / "proxy-restore.json"
        if key:
            self.key = key

    @staticmethod
    def _get(key, name):
        try:
            return winreg.QueryValueEx(key, name)[0]
        except FileNotFoundError:
            return None

    def _notify(self):
        if self.key == type(self).key:
            for flag in (39, 37):
                ct.windll.wininet.InternetSetOptionW(None, flag, None, 0)

    def enable(self, port):
        if self.journal.exists():
            self.restore()
        target = "127.0.0.1:" + str(port)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            if self._get(key, "AutoConfigURL"):
                raise ValueError("此用户已使用 PAC。请使用本机端口模式，或先自行关闭 PAC。")
            old = {n:self._get(key,n) for n in ("ProxyEnable","ProxyServer")}
            atomic_write(self.journal, json.dumps({"old":old,"target":target}).encode())
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, target)
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
        self._notify()

    def restore(self):
        if not self.journal.exists():
            return
        state = json.loads(self.journal.read_bytes())
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            if self._get(key, "ProxyServer") == state["target"]:
                for name, typ in (("ProxyEnable",winreg.REG_DWORD),("ProxyServer",winreg.REG_SZ)):
                    if name == "ProxyEnable" and self._get(key, name) != 1:
                        continue
                    old = state["old"][name]
                    if old is None:
                        try:
                            winreg.DeleteValue(key, name)
                        except FileNotFoundError:
                            pass
                    else:
                        winreg.SetValueEx(key, name, 0, typ, old)
        self._notify()
        self.journal.unlink()
