"""Test the actual installer or mounted disk image in an isolated runner."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

root=Path(__file__).resolve().parents[1]
win=os.name=="nt"


def smoke(exe,report):
    p=subprocess.run([str(exe),"--smoke-test",str(report)],timeout=65)
    if p.returncode or not report.exists():
        details=report.read_text("utf-8") if report.exists() else "no result file"
        raise RuntimeError("Packaged app failed smoke test: "+details)
    result=json.loads(report.read_bytes());assert result["ui"] and result["selector"] and result["core"]
    print("Installed GUI / controller / selector:",result)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        temp=Path(tmp);report=temp/"result.json"
        if win:
            setup=next((root/"release").glob("*setup.exe"));destination=temp/"installed"
            subprocess.run([str(setup),"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART",f"/DIR={destination}"],check=True,timeout=120)
            try:smoke(destination/"RouteDesk.exe",report)
            finally:subprocess.run([str(destination/"unins000.exe"),"/VERYSILENT","/NORESTART"],check=True,timeout=90)
            if (destination/"RouteDesk.exe").exists():raise RuntimeError("Uninstall did not remove the executable")
        else:
            image=next((root/"release").glob("*.dmg"));mount=temp/"volume";mount.mkdir()
            subprocess.run(["hdiutil","attach","-readonly","-nobrowse","-mountpoint",str(mount),str(image)],check=True)
            try:subprocess.run(["ditto",str(mount/"RouteDesk.app"),str(temp/"RouteDesk.app")],check=True)
            finally:subprocess.run(["hdiutil","detach",str(mount)],check=True)
            smoke(temp/"RouteDesk.app"/"Contents"/"MacOS"/"RouteDesk",report)
        out=root/"reports";out.mkdir(exist_ok=True);(out/"packaged-smoke.json").write_bytes(report.read_bytes())
