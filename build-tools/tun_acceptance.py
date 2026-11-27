"""Exercise native TUN only inside the disposable Actions machine."""
import json
import os
from pathlib import Path
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from engine import Client, DEVICE, available, routes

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
        finally:client.close()
    after=routes()
    if [r["interface"] for r in before]!=[r["interface"] for r in after]:
        raise AssertionError("Default routes were not restored")
    result["routes_restored"]=True
    out=root/"reports";out.mkdir(exist_ok=True)
    (out/"tun.json").write_text(json.dumps(result,ensure_ascii=False),encoding="utf-8")
    print(result)
