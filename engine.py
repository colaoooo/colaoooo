import ctypes
import http.client
import json
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import time
from urllib import request, parse, error
import yaml
from profiles import DEMO, OWNED, compose, parse_profile

WINDOWS=os.name=="nt"
if WINDOWS:
    from windows_support import atomic_write, crypt, InstanceLock, SystemProxy, ChildJob, routes
else:
    from mac_support import atomic_write, crypt, InstanceLock, SystemProxy, routes
DEVICE="RouteDesk" if WINDOWS else "utun82"
FLAGS=subprocess.CREATE_NO_WINDOW if WINDOWS else 0
DEFAULT_PORT=17897


def home():
    return (Path(os.environ["LOCALAPPDATA"]) if WINDOWS else Path.home()/"Library"/"Application Support")/"RouteDesk"


def binary():
    name="mihomo.exe" if WINDOWS else "mihomo"
    base=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))
    for p in [base/name, Path(sys.executable).parent/name,base/"vendor"/name]:
        if p.is_file():return p
    raise ValueError("找不到随附的 Mihomo 内核，请重新安装完整发布包。")


def supervisor(args):
    child=subprocess.Popen(args,stdin=subprocess.DEVNULL)
    try:
        while child.poll() is None:
            readable,_,_=select.select([0],[],[],0.2)
            if readable and not os.read(0,1):break
        return child.poll() or 0
    finally:
        if child.poll() is None:
            child.terminate()
            try:child.wait(3)
            except subprocess.TimeoutExpired:child.kill();child.wait()


def available(port=0):
    with socket.socket() as sock:
        if WINDOWS:sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        else:sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        sock.bind(("127.0.0.1",port))
        return sock.getsockname()[1]


class Client:
    def __init__(self,folder=None,exe=None):
        self.dir=Path(folder or home())
        self.lock=InstanceLock(self.dir)
        self.exe=Path(exe or binary())
        self.proxy=SystemProxy(self.dir)
        self.proc=self.job=None
        self.session=self.dir/"session.yaml"
        self.record=self.dir/"profile.bin"
        self.proxy.restore()
        self.session.unlink(missing_ok=True)
        for f in self.dir.glob("check-*.yaml"):f.unlink(missing_ok=True)
        self.entry=json.loads(crypt(self.record.read_bytes(),False)) if self.record.exists() else {"label":"直连示例","url":"","profile":DEMO}
        self.owned=[]
        self.port=DEFAULT_PORT;self.tun=False

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def validate(self,cfg):
        fd,name=tempfile.mkstemp(prefix="check-",suffix=".yaml",dir=self.dir)
        try:
            with os.fdopen(fd,"wb") as f:f.write(yaml.safe_dump(cfg,allow_unicode=True,sort_keys=False).encode())
            r=subprocess.run([str(self.exe),"-t","-d",str(self.dir),"-f",name],capture_output=True,timeout=25,creationflags=FLAGS)
            if r.returncode:raise ValueError("内核校验失败。请检查节点字段、策略组引用和规则依赖。")
        finally:Path(name).unlink(missing_ok=True)

    def install(self,raw,label,url=""):
        if self.running:raise ValueError("请先断开连接，再更换配置。")
        obj=parse_profile(raw)
        cfg=compose(obj,DEFAULT_PORT,17999,"validation",False,DEVICE)
        self.validate(cfg)
        record={"label":label,"url":url,"profile":obj}
        atomic_write(self.record,crypt(json.dumps(record,ensure_ascii=False).encode(),True))
        self.entry=record
        self.owned=sorted(set(obj)&OWNED)
        return self.owned

    def api(self,path,method="GET",payload=None):
        body=None if payload is None else json.dumps(payload).encode()
        conn=http.client.HTTPConnection("127.0.0.1",self.controller,timeout=2)
        try:
            conn.request(method,path,body,{"Authorization":"Bearer "+self.token,"Content-Type":"application/json"})
            r=conn.getresponse()
            if r.status>=400:
                raise error.HTTPError(path,r.status,"内核拒绝请求",r.headers,None)
            raw=r.read(8*1024*1024)
        finally:conn.close()
        return json.loads(raw) if raw else None

    def start(self,port=DEFAULT_PORT,tun=False,system=False):
        if self.running:raise ValueError("连接已经启动。")
        if self.proc:self.stop()
        if not 1<=port<=65535:raise ValueError("端口应在 1 至 65535 之间。")
        if tun:
            if not (ctypes.windll.shell32.IsUserAnAdmin() if WINDOWS else os.geteuid()==0):
                raise ValueError("TUN 需要管理员权限；普通权限可使用本机代理。")
            existing=[r["interface"].lower() for r in routes()]
            if any(i.startswith(("meta","mihomo","clash","utun","routedesk","wintun")) for i in existing):
                raise ValueError("当前默认路由已使用其他虚拟网卡，请先关闭其他 TUN。")
        try:available(port)
        except OSError:raise ValueError("本地端口已被占用，请更换端口。") from None
        self.controller=available()
        while self.controller==port:self.controller=available()
        self.token=secrets.token_urlsafe(32)
        cfg=compose(self.entry["profile"],port,self.controller,self.token,tun,DEVICE)
        self.validate(cfg)
        command=[str(self.exe),"-d",str(self.dir),"-f",str(self.session)]
        try:
            atomic_write(self.session,yaml.safe_dump(cfg,allow_unicode=True,sort_keys=False).encode())
            if not WINDOWS:
                prefix=[sys.executable] if getattr(sys,"frozen",False) else [sys.executable,str(Path(__file__).with_name("app.py"))]
                command=prefix+["--core-supervisor"]+command
            self.proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=FLAGS)
            if WINDOWS:self.job=ChildJob(self.proc)
            deadline=time.monotonic()+10
            while self.running and time.monotonic()<deadline:
                try:
                    if self.api("/version").get("version"):break
                except (OSError,error.URLError):pass
                time.sleep(0.12)
            else:raise ValueError("内核启动失败，请检查端口、权限和配置依赖。")
            if tun:
                route_deadline=time.monotonic()+5
                while True:
                    table=routes()
                    if len(table)==2 and all(r["interface"].lower()==DEVICE.lower() for r in table):break
                    if time.monotonic()>=route_deadline:break
                    time.sleep(.25)
                if len(table)!=2 or any(row["interface"].lower()!=DEVICE.lower() for row in table):
                    raise ValueError("双栈路由未同时进入渡线，已撤回此次 TUN 启动。")
            if system:self.proxy.enable(port)
            self.port,self.tun=port,tun
        except Exception:
            self.stop();raise

    def groups(self):
        return {k:v for k,v in self.api("/proxies")["proxies"].items() if v.get("type")=="Selector" and k!="GLOBAL"}

    def choose(self,group,node):
        self.api("/proxies/"+parse.quote(group,safe=""),"PUT",{"name":node})
        if self.groups().get(group,{}).get("now")!=node:raise ValueError("内核未确认节点选择。")

    def stop(self):
        try:self.proxy.restore()
        finally:
            try:
                if self.proc:
                    if self.proc.stdin:self.proc.stdin.close()
                    if self.running and WINDOWS:self.proc.terminate()
                    try:self.proc.wait(5)
                    except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(3)
            finally:
                if self.job:self.job.close();self.job=None
                self.proc=None;self.session.unlink(missing_ok=True)
    def close(self):
        try:self.stop()
        finally:self.lock.close()
