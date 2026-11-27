import copy
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import yaml
from engine import Client, DEFAULT_PORT, DEVICE, WINDOWS, routes, supervisor
from profiles import DEMO, LIMIT, download

BG="#f3f5f0"; INK="#173f38"; MUTED="#536a62"; ACCENT="#186e58"; WHITE="#ffffff"
FONT="Microsoft YaHei UI" if WINDOWS else "PingFang SC"


class Desk:
    def __init__(self,root,client):
        self.root,self.client=root,client
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.busy=False;self.closing=False;self.group_map={}
        root.title("渡线 RouteDesk");root.geometry("850x650");root.minsize(730,570);root.configure(bg=BG)
        style=ttk.Style();style.theme_use("clam")
        style.configure(".",font=(FONT,10),background=BG,foreground=INK)
        style.configure("TButton",padding=(12,7));style.configure("Primary.TButton",background=ACCENT,foreground=WHITE)
        style.map("Primary.TButton",background=[("active","#145b49"),("disabled","#899b91")])
        style.configure("TNotebook.Tab",padding=(19,8));style.configure("Treeview",rowheight=27)
        header=tk.Frame(root,bg=INK);header.pack(fill="x")
        tk.Label(header,text="渡线",font=(FONT,25,"bold"),fg=WHITE,bg=INK).pack(side="left",padx=(26,8),pady=15)
        tk.Label(header,text="RouteDesk",font=(FONT,14),fg="#b8dbcd",bg=INK).pack(side="left")
        self.badge=tk.Label(header,text="已断开",bg="#31594f",fg="white",font=(FONT,10),padx=15,pady=6)
        self.badge.pack(side="right",padx=25)
        self.note=tk.StringVar(value="就绪");ttk.Label(root,textvariable=self.note,wraplength=790).pack(side="bottom",fill="x",padx=24,pady=12)
        self.tabs=ttk.Notebook(root);self.tabs.pack(expand=True,fill="both",padx=20,pady=(16,0))
        self.pages=[]
        for title in ("连接","配置与节点","路由诊断"):
            page=ttk.Frame(self.tabs,padding=18);self.tabs.add(page,text=title);self.pages.append(page)
        self.profile=tk.StringVar();self.port=tk.StringVar(value=str(DEFAULT_PORT));self.mode=tk.StringVar(value="本机端口")
        self.group=tk.StringVar();self.node=tk.StringVar()
        self.connection_page();self.profiles_page();self.diagnosis_page()
        self.refresh_local()
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after(1200,self.tick)

    def heading(self,parent,text):
        ttk.Label(parent,text=text,font=(FONT,14,"bold")).pack(anchor="w",pady=(0,7))

    def row(self,parent):
        f=ttk.Frame(parent);f.pack(anchor="w",fill="x",pady=5);return f

    def button(self,parent,label,func,primary=False):
        b=ttk.Button(parent,text=label,command=func,style="Primary.TButton" if primary else "TButton")
        b.pack(side="left",padx=(0,7));return b

    def connection_page(self):
        p=self.pages[0];self.heading(p,"当前配置")
        ttk.Label(p,textvariable=self.profile,font=(FONT,12),foreground=ACCENT).pack(anchor="w")
        r=self.row(p);ttk.Label(r,text="连接方式").pack(side="left",padx=(0,12))
        modes=["本机端口","Windows 系统代理","双栈 TUN"] if WINDOWS else ["本机端口","双栈 TUN"]
        self.mode_box=ttk.Combobox(r,textvariable=self.mode,values=modes,state="readonly",width=18);self.mode_box.pack(side="left")
        ttk.Label(r,text="监听端口").pack(side="left",padx=(20,8))
        self.port_box=ttk.Entry(r,textvariable=self.port,width=8);self.port_box.pack(side="left")
        r=self.row(p);self.connect_button=self.button(r,"连接",self.connect,True)
        self.button(r,"复制代理地址",self.copy_address)
        ttk.Separator(p).pack(fill="x",pady=17);self.heading(p,"出站策略")
        r=self.row(p)
        self.groups=ttk.Combobox(r,textvariable=self.group,state="readonly",width=18);self.groups.pack(side="left",padx=(0,8))
        self.groups.bind("<<ComboboxSelected>>",lambda e:self.refresh_nodes())
        self.nodes=ttk.Combobox(r,textvariable=self.node,state="readonly",width=28);self.nodes.pack(side="left",padx=(0,8))
        self.button(r,"应用节点",self.choose)
        ttk.Label(p,text="本机端口支持 HTTP 和 SOCKS5。直连示例用于检查客户端，导入自己的配置后可选择代理节点。",
                  wraplength=690,foreground=MUTED).pack(anchor="w",pady=12)

    def profiles_page(self):
        p=self.pages[1];self.heading(p,"配置来源")
        r=self.row(p);self.button(r,"导入文件",self.file);self.button(r,"导入订阅",self.url)
        self.button(r,"粘贴配置",self.paste);self.button(r,"更新订阅",self.update)
        self.tree=ttk.Treeview(p,columns=("name","type","server","port"),show="headings",height=7)
        for key,title,w in (("name","节点名称",170),("type","协议",85),("server","服务器",200),("port","端口",62)):
            self.tree.heading(key,text=title);self.tree.column(key,width=w)
        self.tree.pack(fill="both",expand=True,pady=8);self.tree.bind("<Double-1>",lambda e:self.edit(False))
        r=self.row(p);self.button(r,"新增节点",lambda:self.edit(True));self.button(r,"编辑节点",lambda:self.edit(False))
        self.button(r,"移除节点",self.remove)

    def diagnosis_page(self):
        p=self.pages[2];self.heading(p,"系统实际选择的出口")
        self.diag=tk.StringVar(value="点击检测，查看 Windows 或 macOS 为 IPv4 和 IPv6 选择的网卡。")
        ttk.Label(p,textvariable=self.diag,font=(FONT,11),wraplength=680,justify="left").pack(anchor="w",pady=10)
        self.button(self.row(p),"检测当前路由",self.diagnose,True)

    def refresh_local(self):
        e=self.client.entry
        self.profile.set(e["label"]+"   ·   "+str(len(e["profile"].get("proxies",[])))+" 个节点")
        self.tree.delete(*self.tree.get_children())
        for i,n in enumerate(e["profile"].get("proxies",[])):
            self.tree.insert("","end",iid=str(i),values=[n.get(k,"") for k in ("name","type","server","port")])
        state=self.client.running
        self.connect_button.configure(text="断开连接" if state else "连接")
        self.badge.configure(text=("已连接 · "+self.mode.get()) if state else "已断开")
        self.mode_box.configure(state="disabled" if state else "readonly");self.port_box.configure(state="disabled" if state else "normal")
        if not state:self.fill_groups({})

    def fill_groups(self,groups):
        self.group_map=groups;keys=list(groups);self.groups["values"]=keys
        if self.group.get() not in keys:self.group.set(keys[0] if keys else "")
        self.refresh_nodes()

    def refresh_nodes(self):
        group=self.group_map.get(self.group.get(),{});self.nodes["values"]=group.get("all",[])
        self.node.set(group.get("now",""))

    def run(self,work,done,status):
        if self.busy:return
        self.busy=True;self.note.set(status);future=self.pool.submit(work)
        def poll():
            if not future.done():
                self.root.after(80,poll);return
            self.busy=False
            try:result=future.result();done(result)
            except Exception as ex:
                text=str(ex) if isinstance(ex,ValueError) and not isinstance(ex,UnicodeError) else "操作失败，请检查输入、网络、权限和内核状态。"
                self.note.set(text)
                if not self.closing:messagebox.showerror("渡线",text,parent=self.root)
            self.refresh_local()
            if self.closing:self.finish()
        self.root.after(60,poll)

    def connect(self):
        if self.busy:return
        if self.client.running:
            self.run(self.client.stop,lambda _:self.note.set("已断开连接。"),"正在断开…");return
        try:port=int(self.port.get())
        except ValueError:self.note.set("请输入数字端口。");return
        mode=self.mode.get()
        def start():
            self.client.start(port,mode=="双栈 TUN",mode=="Windows 系统代理")
            return self.client.groups()
        def ready(groups):
            self.fill_groups(groups);self.note.set(f"本机代理已就绪　127.0.0.1:{port}")
        self.run(start,ready,"正在校验配置并启动内核…")

    def choose(self):
        g,n=self.group.get(),self.node.get()
        if not self.client.running or not g or not n:return
        def work():self.client.choose(g,n);return self.client.groups()
        def done(v):self.fill_groups(v);self.note.set("内核已确认出站节点。")
        self.run(work,done,"正在切换…")

    def copy_address(self):
        if not self.client.running:self.note.set("请先连接以确认端口。");return
        self.root.clipboard_clear();self.root.clipboard_append(f"http://127.0.0.1:{self.client.port}");self.note.set("已复制 HTTP 代理地址。")

    def editable(self):
        if self.busy or self.client.running:self.note.set("请等待当前操作完成并断开连接后再编辑。");return False
        return True

    def install(self,reader,label,url=""):
        def done(fields):
            self.note.set("配置已校验并保存。"+(" 应用接管字段："+ "、".join(fields) if fields else ""))
        self.run(lambda:self.client.install(reader(),label,url),done,"正在导入并校验…")

    def file(self):
        if not self.editable():return
        name=filedialog.askopenfilename(filetypes=[("配置或订阅","*.yaml *.yml *.txt"),("所有文件","*")])
        if name:
            path=Path(name)
            def read():
                with path.open("rb") as f:return f.read(LIMIT+1)
            self.install(read,path.name)

    def url(self):
        if not self.editable():return
        u=simpledialog.askstring("HTTPS 订阅","订阅地址",show="•",parent=self.root)
        if u:self.install(lambda:download(u.strip()),"HTTPS 订阅",u.strip())

    def update(self):
        if not self.editable():return
        u=self.client.entry["url"]
        if u:self.install(lambda:download(u),"HTTPS 订阅",u)
        else:self.note.set("当前配置为本地副本。可通过“导入订阅”关联一个订阅地址。")

    def paste(self):
        if not self.editable():return
        self.editor("粘贴 YAML、分享链接或 Base64 订阅","",lambda s:self.install(lambda:s.encode(),"粘贴配置"))

    def editor(self,title,value,save):
        w=tk.Toplevel(self.root);w.title(title);w.geometry("620x470");w.transient(self.root);w.grab_set()
        ttk.Label(w,text=title,font=(FONT,15,"bold")).pack(anchor="w",padx=16,pady=10)
        area=tk.Text(w,wrap="none",font=("Consolas",11),undo=True);area.pack(expand=True,fill="both",padx=16);area.insert("1.0",value);area.focus()
        def commit():
            content=area.get("1.0","end-1c")
            try:save(content)
            except (ValueError,yaml.YAMLError):messagebox.showerror(title,"节点必须是有效的 YAML 对象；名称、类型、服务器和端口必填。",parent=w);return
            w.destroy()
        bottom=ttk.Frame(w);bottom.pack(anchor="e",padx=12,pady=10);self.button(bottom,"保存并校验",commit,True);self.button(bottom,"取消",w.destroy)

    def edit(self,new):
        if not self.editable():return
        sels=self.tree.selection()
        if not new and not sels:self.note.set("请先选择一个节点。");return
        cfg=copy.deepcopy(self.client.entry["profile"]);nodes=cfg.setdefault("proxies",[])
        idx=None if new else int(sels[0])
        item={"name":"新节点","type":"socks5","server":"127.0.0.1","port":1080} if new else nodes[idx]
        def save(text):
            node=yaml.safe_load(text)
            if not isinstance(node,dict) or not all(k in node for k in ("name","type","server","port")):raise ValueError()
            if idx is None:
                nodes.append(node)
                for group in cfg.get("proxy-groups",[]):
                    if group.get("type")=="select" and isinstance(group.get("proxies"),list):group["proxies"].append(node["name"]);break
            else:
                old=nodes[idx]["name"];nodes[idx]=node
                if old!=node["name"]:replace_refs(cfg,old,node["name"])
            self.install(lambda:yaml.safe_dump(cfg,allow_unicode=True).encode(),"本地编辑副本")
        self.editor("编辑节点 YAML · 保存为本地副本",yaml.safe_dump(item,allow_unicode=True,sort_keys=False),save)

    def remove(self):
        if not self.editable() or not self.tree.selection():return
        cfg=copy.deepcopy(self.client.entry["profile"]);idx=int(self.tree.selection()[0]);name=cfg["proxies"][idx]["name"]
        if not messagebox.askyesno("移除节点","移除选中节点并保存为本地副本？规则仍引用该节点时校验会拒绝保存。",parent=self.root):return
        cfg["proxies"].pop(idx)
        for g in cfg.get("proxy-groups",[]):
            if name in g.get("proxies",[]):g["proxies"].remove(name)
        self.install(lambda:yaml.safe_dump(cfg,allow_unicode=True).encode(),"本地编辑副本")

    def diagnose(self):
        def work():
            table=routes();text=[]
            for row in table:
                iface=row["interface"];address=row["address"]
                text.append(("IPv6" if ":" in address else "IPv4")+f"　{address}\n出口　"+(iface or "无可用路由"))
            if self.client.running:text.append("控制器已就绪　Mihomo "+self.client.api("/version")["version"])
            if self.client.running and self.client.tun:
                text.append("双栈均经过渡线" if all(r["interface"].lower()==DEVICE.lower() for r in table) else "检测到出口偏离渡线")
            return "\n\n".join(text)
        def done(v):self.diag.set(v);self.note.set("路由检测完成。")
        self.run(work,done,"正在查询系统路由…")

    def tick(self):
        if not self.busy and self.client.proc and not self.client.running:
            self.run(self.client.stop,lambda _:self.note.set("内核已意外退出，已清理连接。"),"正在恢复设置…")
        if not self.closing:self.root.after(1200,self.tick)

    def close(self):
        self.closing=True
        if self.busy:self.note.set("当前操作完成后退出。");return
        self.finish()

    def finish(self):
        try:self.client.close()
        finally:self.pool.shutdown(wait=False);self.root.destroy()


def replace_refs(cfg,old,new):
    for group in cfg.get("proxy-groups",[]):
        if "proxies" in group:group["proxies"]=[new if s==old else s for s in group["proxies"]]
    for i,rule in enumerate(cfg.get("rules",[])):
        bits=rule.split(",");idx=-2 if bits[-1]=="no-resolve" else -1
        if len(bits)>abs(idx) and bits[idx]==old:bits[idx]=new;cfg["rules"][i]=",".join(bits)


def main():
    if sys.argv[1:2]==["--core-supervisor"]:return supervisor(sys.argv[2:])
    if sys.argv[1:2]==["--smoke-test"]:
        import json
        result=Path(sys.argv[2])
        with tempfile.TemporaryDirectory() as tmp:
            client=Client(Path(tmp))
            try:
                from engine import available
                url=os.environ.get("ROUTEDESK_QA_PROFILE_URL","")
                if url:client.install(download(url),"验收示例",url)
                client.start(available());groups=client.groups();version=client.api("/version")["version"]
                if "本地测试" not in groups:raise RuntimeError("No demo selector")
                root=tk.Tk();root.withdraw();ui=Desk(root,client);root.update_idletasks();ui.finish()
                result.write_text(json.dumps({"core":version,"ui":True,"selector":True,"https_import":bool(url)}),encoding="utf-8")
            except Exception as exc:
                import traceback
                frames=[f"{Path(f.filename).name}:{f.lineno}:{f.name}" for f in traceback.extract_tb(exc.__traceback__)]
                result.write_text(json.dumps({"error":type(exc).__name__,"detail":str(exc),"frames":frames},ensure_ascii=False),encoding="utf-8")
                return 1
            finally:client.close()
        return 0
    root=tk.Tk();root.withdraw()
    try:client=Client()
    except Exception as e:
        messagebox.showerror("渡线",str(e) if isinstance(e,ValueError) else "无法打开应用数据或内核。",parent=root);root.destroy();return 1
    Desk(root,client);root.deiconify();root.mainloop();return 0

if __name__=="__main__":sys.exit(main())
