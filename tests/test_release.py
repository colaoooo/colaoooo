import base64
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import yaml
from profiles import DEMO, LIMIT, compose, download, parse_profile, share, SecureRedirect
from engine import Client, DEVICE, WINDOWS, available, routes
from app import replace_refs


def b64(s):return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


class Formats(unittest.TestCase):
    def test_standalone_yaml(self):self.assertEqual(parse_profile(yaml.safe_dump(DEMO).encode()),DEMO)
    def test_bad_yaml(self):
        for s in (b"",b"broken: [",b"foo: 5",b"rules: &r [MATCH,DIRECT]\nrule-providers: *r",b"x"*(LIMIT+1)):
            with self.subTest(s=s[:12]),self.assertRaises(ValueError):parse_profile(s)
    def test_share_links(self):
        samples={"vless":"vless://00000000-0000-4000-8000-000000000001@example.invalid:443?security=tls&type=ws&path=%2Fx#one",
                 "trojan":"trojan://secret@example.invalid:443#two","ss":"ss://"+b64("aes-256-gcm:secret")+"@example.invalid:443#three",
                 "hysteria2":"hy2://secret@example.invalid:443?obfs=salamander&obfs-password=test#four",
                 "vmess":"vmess://"+b64(json.dumps({"ps":"five","add":"example.invalid","port":443,"id":"00000000-0000-4000-8000-000000000001","net":"ws","tls":"tls"}))}
        batch="\n".join(samples.values())
        for data in (batch,b64(batch)):
            self.assertEqual([n["type"] for n in parse_profile(data.encode())["proxies"]],list(samples))
    def test_legacy_shadowsocks(self):
        self.assertEqual(share("ss://"+b64("aes-256-gcm:p:a@example.invalid:1234")+"#x")["password"],"p:a")
    def test_unsupported_transport(self):
        with self.assertRaises(ValueError):share("vless://user@example.invalid:443?type=xhttp")
    def test_duplicate(self):
        with self.assertRaises(ValueError):parse_profile(b"trojan://p@a.invalid:443#same\ntrojan://p@b.invalid:443#same")
    def test_plain_http_and_downgrade(self):
        with self.assertRaises(ValueError):download("http://example.invalid/sub")
        with self.assertRaises(ValueError):SecureRedirect().redirect_request(None,None,302,"",{},"http://example.invalid/")
    def test_size_limit(self):
        from io import BytesIO
        from unittest.mock import MagicMock
        opener=MagicMock();opener.open.return_value=BytesIO(b"x"*(LIMIT+1))
        with patch("profiles.request.build_opener",return_value=opener),self.assertRaises(ValueError):download("https://example.invalid/sub")
    def test_owner_fields_and_rules(self):
        p=dict(copy.deepcopy(DEMO),tun={"enable":False},ipv6=False,**{"allow-lan":True,"external-controller":"0.0.0.0:90"})
        p["dns"]={"listen":"0.0.0.0:53","nameserver-policy":{"example.invalid":["1.1.1.1"]}}
        c=compose(p,18001,18002,"x",True,DEVICE)
        self.assertTrue(c["ipv6"] and c["tun"]["strict-route"]);self.assertFalse(c["allow-lan"])
        self.assertEqual(c["external-controller"],"127.0.0.1:18002");self.assertNotIn("listen",c["dns"])
        self.assertEqual(c["dns"]["nameserver-policy"],p["dns"]["nameserver-policy"])
        self.assertEqual(c["rules"],p["rules"]);self.assertFalse(p["tun"]["enable"])
    def test_rename(self):
        cfg={"rules":["MATCH,a","GEOIP,CN,a,no-resolve"],"proxy-groups":[{"name":"g","proxies":["a"]}]}
        replace_refs(cfg,"a","b")
        self.assertEqual(cfg["rules"],["MATCH,b","GEOIP,CN,b,no-resolve"]);self.assertEqual(cfg["proxy-groups"][0]["proxies"],["b"])


class SystemIntegration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.folder=Path(self.temp.name);self.c=Client(self.folder)
    def tearDown(self):
        self.c.close();self.temp.cleanup()
    def test_instance_lock(self):
        with self.assertRaises(ValueError):Client(self.folder)
    def test_secret_persistence_and_invalid_rollback(self):
        node=b"trojan://synthetic-secret@example.invalid:443#alpha"
        self.c.install(node,"local","https://example.invalid/test-subscription")
        before=self.c.record.read_bytes()
        self.assertNotIn(b"synthetic-secret",before);self.assertNotIn(b"test-subscription",before)
        with self.assertRaises(ValueError):self.c.install(b"rules: [MATCH,no-such-group]","bad")
        self.assertEqual(self.c.record.read_bytes(),before)
        self.c.close();self.c=Client(self.folder)
        self.assertEqual(self.c.entry["profile"]["proxies"][0]["password"],"synthetic-secret")
    def test_port_collision(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1",0));s.listen()
            with self.assertRaisesRegex(ValueError,"端口"):self.c.start(s.getsockname()[1])
    def test_connection_roundtrip(self):
        class Echo(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200);self.end_headers();self.wfile.write(b"routedesk-integration")
            def log_message(self,*args):pass
        with ThreadingHTTPServer(("127.0.0.1",0),Echo) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                self.c.start(available());port=self.c.port
                self.assertIn("version",self.c.api("/version"))
                wrong=self.c.token;self.c.token="wrong"
                with self.assertRaises(HTTPError) as err:self.c.api("/version")
                self.assertEqual(err.exception.code,401);self.c.token=wrong
                self.c.choose("本地测试","DIRECT")
                def through():
                    c=http.client.HTTPConnection("127.0.0.1",port,timeout=4)
                    try:
                        c.request("GET","http://127.0.0.1:%s/probe"%server.server_port);r=c.getresponse();return r.read()
                    finally:c.close()
                self.assertEqual(through(),b"routedesk-integration")
                self.c.choose("本地测试","REJECT")
                try:self.assertNotEqual(through(),b"routedesk-integration")
                except (OSError,http.client.HTTPException):pass
                with self.assertRaises(ValueError):self.c.install(b"rules: []","x")
                self.c.stop();self.assertFalse(self.c.session.exists())
                with socket.socket() as probe:self.assertNotEqual(probe.connect_ex(("127.0.0.1",port)),0)
                self.c.start(port);self.assertTrue(self.c.running)
            finally:server.shutdown()
    def test_tun_preflight(self):
        name="ctypes.windll.shell32.IsUserAnAdmin" if WINDOWS else "os.geteuid"
        with patch(name,return_value=0 if WINDOWS else 501):
            with self.assertRaisesRegex(ValueError,"管理员"):self.c.start(available(),tun=True)
        with patch(name,return_value=1 if WINDOWS else 0),patch("engine.routes",return_value=[{"interface":"Meta" if WINDOWS else "utun9"}]):
            with self.assertRaisesRegex(ValueError,"其他虚拟网卡"):self.c.start(available(),tun=True)
    def test_live_route_lookup(self):
        self.assertEqual([r["address"] for r in routes()],["1.1.1.1","2606:4700:4700::1111"])
    @unittest.skipUnless(WINDOWS,"WinINET only")
    def test_proxy_restore_and_external_change(self):
        import winreg,uuid
        from windows_support import SystemProxy
        sub="Software\\RouteDeskTest-"+uuid.uuid4().hex
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,sub) as k:winreg.SetValueEx(k,"ProxyEnable",0,winreg.REG_DWORD,0)
        try:
            proxy=SystemProxy(self.folder,sub);proxy.enable(18000);proxy.restore()
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,sub) as k:self.assertEqual(winreg.QueryValueEx(k,"ProxyEnable")[0],0)
            proxy.enable(18001)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,sub,0,winreg.KEY_SET_VALUE) as k:winreg.SetValueEx(k,"ProxyServer",0,winreg.REG_SZ,"example.invalid:80")
            proxy.restore()
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,sub) as k:self.assertEqual(winreg.QueryValueEx(k,"ProxyServer")[0],"example.invalid:80")
        finally:winreg.DeleteKey(winreg.HKEY_CURRENT_USER,sub)

if __name__=="__main__":unittest.main()
