"""Exercise native TUN only inside the disposable Actions machine."""
import json
import os
import ipaddress
import socket
import struct
from pathlib import Path
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from engine import Client, DEVICE, available, routes


def packet_checks():
    results=[]
    for address,family,kind,pool in [("198.51.100.53",socket.AF_INET,1,"198.18.0.0/16"),
                                    ("2001:db8::53",socket.AF_INET6,28,"fdfe:dcba:9876::/64")]:
        q=struct.pack("!6H",42,0x100,1,0,0,0)+b"\x07routeqa\x07example\x03net\x00"+struct.pack("!2H",kind,1)
        with socket.socket(family,socket.SOCK_DGRAM) as sock:
            sock.settimeout(4);sock.sendto(q,(address,53));reply=sock.recv(4096)
        rid,flags,_,answers,_,_=struct.unpack("!6H",reply[:12])
        if rid!=42 or flags & 15 or not answers:raise AssertionError("Missing intercepted DNS answer")
        length=4 if kind==1 else 16
        ip=ipaddress.ip_address(reply[-length:])
        if ip not in ipaddress.ip_network(pool):raise AssertionError("DNS reply outside the TUN fake-IP range")
        results.append("IPv4" if kind==1 else "IPv6")
    return results

if __name__=="__main__":
    if os.environ.get("ROUTEDESK_EPHEMERAL_RUNNER")!="1":
        raise SystemExit("Run only in a disposable VM scoped for network tests.")
    before=routes()
    with tempfile.TemporaryDirectory() as tmp:
        client=Client(Path(tmp))
        try:
            try:client.start(available(),tun=True)
            except ValueError as exc:
                if not any(marker in str(exc) for marker in ("双栈路由未同时","其他虚拟网卡")):raise
                if client.running:raise AssertionError("Rejected TUN left a live core")
                result={"result":"guarded","reason":str(exc)}
            else:
                actual=routes()
                if len(actual)!=2 or any(r["interface"].lower()!=DEVICE.lower() for r in actual):
                    raise AssertionError("Route no longer belongs to the client")
                result={"result":"dual-stack-routes","interfaces":[r["interface"] for r in actual]}
            if not client.running:
                # The hosted VM may have no public IPv6 uplink. Exercise the
                # driver's IPv6 route and the local resolver without one.
                if "其他虚拟网卡" in result["reason"]:raise AssertionError("QA runner has competing tunnel")
                os.environ["SKIP_SYSTEM_IPV6_CHECK"]="1"
                client.start(available(),tun=True)
                result["test_forced_ipv6"]=True
            result["intercepted_dns"]=packet_checks()
        finally:client.close()
    after=routes()
    if [r["interface"] for r in before]!=[r["interface"] for r in after]:
        raise AssertionError("Default routes were not restored")
    result["routes_restored"]=True
    out=root/"reports";out.mkdir(exist_ok=True)
    (out/"tun.json").write_text(json.dumps(result,ensure_ascii=False),encoding="utf-8")
    print(result)
