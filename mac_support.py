import ctypes as ct
import ctypes.util
import fcntl
import os
from pathlib import Path
import re
import subprocess
import tempfile
from cryptography.fernet import Fernet


def atomic_write(path, data):
    path=Path(path);path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix=".pending-")
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def crypt(data,protect):
    sec=ct.CDLL(ctypes.util.find_library("Security"))
    service=b"io.routedesk.profile.v1";account=b"profile-key"
    length=ct.c_uint32();ptr=ct.c_void_p()
    status=sec.SecKeychainFindGenericPassword(None,len(service),service,len(account),account,
            ct.byref(length),ct.byref(ptr),None)
    if status==0:
        try:key=ct.string_at(ptr,length.value)
        finally:sec.SecKeychainItemFreeContent(None,ptr)
    elif status==-25300 and protect:
        key=Fernet.generate_key()
        if sec.SecKeychainAddGenericPassword(None,len(service),service,len(account),account,len(key),key,None):
            raise OSError("无法将加密密钥写入登录钥匙串。")
    else:raise OSError("无法访问登录钥匙串中的配置密钥。")
    cipher=Fernet(key)
    return cipher.encrypt(data) if protect else cipher.decrypt(data)


class InstanceLock:
    def __init__(self,directory):
        directory.mkdir(parents=True,mode=0o700,exist_ok=True)
        self.stream=(directory/"instance.lock").open("a+b")
        try:fcntl.flock(self.stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            self.stream.close();raise ValueError("渡线已经打开。") from None
    def close(self):self.stream.close()


def routes():
    rows=[]
    for family,address in [("-inet","1.1.1.1"),("-inet6","2606:4700:4700::1111")]:
        r=subprocess.run(["/sbin/route","-n","get",family,address],capture_output=True,text=True,timeout=6)
        def field(key):
            m=re.search(r"(?m)^\s*"+key+r":\s*(\S+)",r.stdout)
            return m.group(1) if m else ""
        rows.append({"address":address,"interface":field("interface"),"prefix":field("destination")})
    return rows


class SystemProxy:
    def __init__(self,directory):pass
    def restore(self):pass
    def enable(self,port):raise ValueError("macOS 可在需要代理的应用里填写本机端口。")
