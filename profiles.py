"""Subscription formats and explicit ownership of the generated runtime."""
import base64
import copy
import json
import ssl
import truststore
from urllib import request, parse
import yaml

LIMIT = 4 * 1024 * 1024
DEMO = {"proxies": [], "proxy-groups": [{"name": "本地测试", "type": "select", "proxies": ["DIRECT","REJECT"]}],
        "rules": ["MATCH,本地测试"]}
OWNED = {"tun","ipv6","mixed-port","port","socks-port","redir-port","tproxy-port","allow-lan","bind-address",
         "external-controller","external-controller-pipe","external-controller-unix","external-controller-tls",
         "external-ui","external-ui-url","secret","mode","profile","listeners","authentication","log-level"}
SUPPORTED = {"proxies","proxy-groups","rules","dns","hosts","sniffer","unified-delay","tcp-concurrent"}


def b64(text):
    try:
        s = "".join(text.split())
        return base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_", validate=True).decode("utf-8")
    except (ValueError, UnicodeError):
        raise ValueError("Base64 内容无效。") from None


def share(line):
    scheme, _, tail = line.partition("://")
    if scheme == "vmess":
        try:
            d = json.loads(b64(tail))
            if not isinstance(d,dict):
                raise ValueError()
            if d.get("net","tcp") not in ("tcp","ws","grpc") or d.get("type","none") not in ("","none"):
                raise ValueError("此 VMess 传输方式需使用 YAML 导入。")
            n = dict(type="vmess", name=d.get("ps") or d["add"], server=d["add"],port=int(d["port"]),
                     uuid=d["id"],alterId=int(d.get("aid") or 0),cipher=d.get("scy") or "auto")
            if d.get("tls") == "tls":
                n.update(tls=True,servername=d.get("sni") or d.get("host") or d["add"])
            if d.get("net") == "ws":
                n.update(network="ws");n["ws-opts"]={"path":d.get("path") or "/", "headers":{"Host":d.get("host") or d["add"]}}
            if d.get("net") == "grpc":
                n.update(network="grpc");n["grpc-opts"]={"grpc-service-name":d.get("path") or ""}
            if d.get("fp"): n["client-fingerprint"]=d["fp"]
            if d.get("alpn"): n["alpn"]=d["alpn"].split(",")
            return n
        except (KeyError, TypeError, json.JSONDecodeError):
            raise ValueError("VMess 节点字段不完整。") from None
    if scheme == "ss" and "@" not in tail.split("#")[0].split("?")[0]:
        payload, sep, tag=tail.partition("#")
        plaintext=b64(payload)
        method, _, rest=plaintext.partition(":")
        password, at, address=rest.rpartition("@")
        if not at: raise ValueError("SS 分享链接缺少服务器。")
        line="ss://"+parse.quote(method+":"+password,safe="")+"@"+address+sep+tag
    u=parse.urlsplit(line)
    if scheme not in ("ss","vless","trojan","hy2","hysteria2") or not u.hostname or not u.username:
        raise ValueError("支持 SS、VMess、VLESS、Trojan 和 Hysteria2 分享链接。")
    qt=parse.parse_qs(u.query, keep_blank_values=True)
    q={k:v[-1] for k,v in qt.items()}
    supported={"security","type","sni","peer","fp","alpn","path","host","serviceName","flow","pbk","sid","spx",
               "encryption","allowInsecure","insecure","obfs","obfs-password","headerType","remarks"}
    if set(q)-supported or q.get("type","tcp") not in ("tcp","ws","grpc") or q.get("headerType","none")!="none":
        raise ValueError("分享链接含首版未支持的参数，请使用完整 YAML 导入。")
    n=dict(name=parse.unquote(u.fragment) or u.hostname, type="hysteria2" if scheme=="hy2" else scheme,
           server=u.hostname,port=u.port or (443 if scheme!="ss" else 0))
    user=parse.unquote(u.username)
    if scheme=="ss":
        if u.password is not None: auth=user+":"+parse.unquote(u.password)
        else: auth=user if ":" in user else b64(user)
        method,sep,pwd=auth.partition(":")
        if not sep or not pwd: raise ValueError("SS 节点缺少密码或加密方式。")
        n.update(cipher=method,password=pwd)
    elif scheme=="vless":
        if q.get("encryption","none")!="none":raise ValueError("此 VLESS 加密参数请使用 YAML 导入。")
        n["uuid"]=user
    else:
        n["password"]=user+(":"+parse.unquote(u.password) if u.password is not None else "")
    if scheme=="vless" and q.get("security","none") not in ("none","tls","reality"):
        raise ValueError("未知 VLESS 安全模式。")
    if scheme=="vless" and q.get("security") in ("tls","reality"):n["tls"]=True
    if q.get("sni") or q.get("peer"): n["servername" if scheme=="vless" else "sni"]=q.get("sni") or q["peer"]
    for src,dest in (("fp","client-fingerprint"),("flow","flow"),("obfs","obfs"),("obfs-password","obfs-password")):
        if q.get(src):n[dest]=q[src]
    if q.get("alpn"):n["alpn"]=q["alpn"].split(",")
    if q.get("allowInsecure",q.get("insecure","0")).lower() in ("1","true"):n["skip-cert-verify"]=True
    if q.get("security")=="reality":
        if not q.get("pbk") or q.get("spx"):raise ValueError("该 Reality 参数组合请使用 YAML 导入。")
        n["reality-opts"]={"public-key":q["pbk"],"short-id":q.get("sid","")}
    if q.get("type")=="ws":
        n["network"]="ws"; n["ws-opts"]={"path":q.get("path","/"),"headers":{"Host":q.get("host",u.hostname)}}
    elif q.get("type")=="grpc":
        n["network"]="grpc"; n["grpc-opts"]={"grpc-service-name":q.get("serviceName","")}
    return n


def parse_profile(raw):
    if len(raw)>LIMIT: raise ValueError("配置超过 4 MiB。")
    text=raw.decode("utf-8-sig").strip()
    if not text:raise ValueError("配置为空。")
    if "://" not in text and ":" not in text:
        text=b64(text).strip()
    lines=[s.strip() for s in text.splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if lines and all(s.split("://")[0] in ("ss","vmess","vless","trojan","hy2","hysteria2") for s in lines):
        obj={"proxies":[share(s) for s in lines]}
    else:
        try:
            if any(isinstance(t,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken)) for t in yaml.scan(text)):
                raise ValueError("请先展开 YAML 锚点。")
            obj=yaml.safe_load(text)
        except (yaml.YAMLError,RecursionError):
            raise ValueError("无法解析 YAML 或分享链接。") from None
    if not isinstance(obj,dict) or not any(k in obj for k in ("proxies","proxy-groups","rules")):
        raise ValueError("需要含内联节点或规则的 Mihomo YAML，或节点分享链接列表。")
    unknown=set(obj)-SUPPORTED-OWNED
    if unknown:
        raise ValueError("配置含未支持的顶层字段，请先导出自包含配置："+"、".join(str(x)[:50] for x in sorted(unknown,key=str)[:5]))
    nodes=obj.get("proxies",[])
    if not isinstance(nodes,list) or len(nodes)>3000:raise ValueError("节点列表格式错误或数量超过 3000。")
    names=[]
    for n in nodes:
        if not isinstance(n,dict) or not all(isinstance(n.get(k),str) and n[k].strip() for k in ("name","type","server")):
            raise ValueError("每个节点必须提供名称、类型和服务器。")
        if type(n.get("port")) is not int or not 1<=n["port"]<=65535:raise ValueError("节点端口应为 1 至 65535。")
        names.append(n["name"])
    if len(set(names))!=len(names):raise ValueError("节点名称重复，请为每个节点设置独立名称。")
    if not isinstance(obj.get("rules",[]),list) or not all(isinstance(r,str) for r in obj.get("rules",[])):
        raise ValueError("rules 必须是字符串列表。")
    if not isinstance(obj.get("proxy-groups",[]),list) or not isinstance(obj.get("dns",{}),dict):
        raise ValueError("策略组或 DNS 结构错误。")
    return obj


def compose(profile, port, controller, token, tun, device):
    cfg={k:copy.deepcopy(v) for k,v in profile.items() if k in SUPPORTED}
    groups=cfg.get("proxy-groups") or []
    if not groups and cfg.get("proxies"):
        names=[n["name"] for n in cfg["proxies"]]
        group="RouteDesk"
        while group in names:group+="_"
        groups=[{"name":group,"type":"select","proxies":names}];cfg["proxy-groups"]=groups
    if not cfg.get("rules"):cfg["rules"]=["MATCH,"+(groups[0]["name"] if groups else "DIRECT")]
    cfg.update({"mode":"rule","mixed-port":port,"bind-address":"127.0.0.1","allow-lan":False,"ipv6":True,
                "external-controller":f"127.0.0.1:{controller}","secret":token,"log-level":"error",
                "profile":{"store-selected":True},"tun":{"enable":tun,"device":device,"stack":"gvisor",
                "auto-route":True,"strict-route":True,"auto-detect-interface":True,"dns-hijack":["any:53","tcp://any:53"]}})
    dns=cfg.setdefault("dns",{})
    dns.pop("listen",None)
    if tun:
        dns.update({"enable":True,"ipv6":True})
        dns.setdefault("enhanced-mode","fake-ip")
        if dns["enhanced-mode"]=="fake-ip":dns.setdefault("fake-ip-range6","fdfe:dcba:9876::1/64")
        dns.setdefault("nameserver",["https://1.1.1.1/dns-query"])
        dns.setdefault("default-nameserver",["1.1.1.1"])
    return cfg


class SecureRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if parse.urlsplit(newurl).scheme!="https":raise ValueError("订阅重定向必须继续使用 HTTPS。")
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def download(url):
    u=parse.urlsplit(url)
    if u.scheme!="https" or not u.hostname or u.username or u.password:
        raise ValueError("请输入有效 HTTPS 订阅地址。")
    opener=request.build_opener(SecureRedirect(),request.HTTPSHandler(context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)))
    try:
        with opener.open(request.Request(url,headers={"User-Agent":"RouteDesk/0.1.0 (Mihomo)"}),timeout=18) as response:
            raw=response.read(LIMIT+1)
    except OSError:
        raise ValueError("订阅下载失败，请检查网络、证书或订阅有效期。") from None
    if len(raw)>LIMIT:raise ValueError("订阅超过 4 MiB。")
    return raw
