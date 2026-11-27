"""Download the pinned upstream build and retain its license and source."""
import gzip
import hashlib
import io
import os
from pathlib import Path
import platform
import sys
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION="v1.19.33"
ASSETS={
    "windows-x64":("mihomo-windows-amd64-compatible-v1.19.33.zip","7aaf636a4f2172dcd8ec34ac4f52797b059195e5afd6409508c963e545f8864d"),
    "macos-intel":("mihomo-darwin-amd64-compatible-v1.19.33.gz","eefe967b74312f70b64efa0dfa54929d00c7af8e94416e1b12df09863a40f35b"),
    "macos-arm64":("mihomo-darwin-arm64-v1.19.33.gz","060b64b0f2c9a310831db0fe4adb2878de67bfa606c311813c1f13966aa504b6")}


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"RouteDesk-build"}),timeout=100) as r:return r.read()


if __name__=="__main__":
    target="windows-x64" if os.name=="nt" else "macos-arm64" if platform.machine()=="arm64" else "macos-intel"
    name,digest=ASSETS[target]
    blob=Path(sys.argv[1]).read_bytes() if len(sys.argv)>1 else fetch("https://github.com/MetaCubeX/mihomo/releases/download/"+VERSION+"/"+name)
    if hashlib.sha256(blob).hexdigest()!=digest:raise SystemExit("Upstream core digest mismatch")
    vendor=ROOT/"vendor";vendor.mkdir(exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(blob)) as z:exe=z.read(next(n for n in z.namelist() if n.endswith(".exe")))
    else:exe=gzip.decompress(blob)
    path=vendor/("mihomo.exe" if os.name=="nt" else "mihomo");path.write_bytes(exe);path.chmod(0o755)
    source=Path(sys.argv[2]).read_bytes() if len(sys.argv)>2 else fetch("https://codeload.github.com/MetaCubeX/mihomo/zip/refs/tags/"+VERSION)
    (vendor/"mihomo-v1.19.33-source.zip").write_bytes(source)
    with zipfile.ZipFile(io.BytesIO(source)) as z:
        license_name=next(n for n in z.namelist() if n.count("/")==1 and n.rsplit("/",1)[1].lower() in ("license","license.txt"))
        (ROOT/"licenses"/"Mihomo-LICENSE.txt").write_bytes(z.read(license_name))
    print("Verified",target,digest)
