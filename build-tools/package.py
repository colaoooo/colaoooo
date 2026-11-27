import importlib.metadata as md
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig

root=Path(__file__).resolve().parents[1]
os.chdir(root)
windows=os.name=="nt"
notices=root/"build"/"notices";notices.mkdir(parents=True,exist_ok=True)
for lib in ("PyYAML","pyinstaller","truststore","cryptography","cffi","pycparser"):
    try:d=md.distribution(lib)
    except md.PackageNotFoundError:continue
    for item in d.files or []:
        if item.name.lower().startswith(("license","copying","notice")):
            source=d.locate_file(item)
            if source.is_file():shutil.copyfile(source,notices/(lib+"-"+item.name))
for p in [Path(sys.base_prefix)/"LICENSE.txt",Path(sysconfig.get_path("stdlib"))/"LICENSE.txt"]:
    if p.exists():shutil.copyfile(p,notices/"Python-LICENSE.txt");break
for p in (Path(sys.base_prefix)/"tcl").glob("*/license.terms"):
    shutil.copyfile(p,notices/(p.parent.name+"-license.terms"))
core="mihomo.exe" if windows else "mihomo"
cmd=[sys.executable,"-m","PyInstaller","--noconfirm","--clean","--onedir","--windowed","--name","RouteDesk",
     "--add-binary",f"vendor/{core}:.","--add-data","licenses:licenses","--add-data","build/notices:licenses/dependencies",
     "--add-data","examples:examples","--add-data","design:design","--add-data","vendor/mihomo-v1.19.33-source.zip:licenses"]
if not windows:cmd+=["--osx-bundle-identifier","io.routedesk.client"]
runtime_ca=Path(sysconfig.get_path("stdlib"))/"codex-rejected-cas.pem"
if runtime_ca.is_file():cmd+=["--add-data",str(runtime_ca)+":."]
subprocess.run(cmd+["app.py"],check=True)
release=root/"release";release.mkdir(exist_ok=True)
if windows:
    shutil.make_archive(str(release/"RouteDesk-0.1.0-windows-x64"),"zip",root/"dist","RouteDesk")
    iscc=shutil.which("ISCC.exe") or str(Path(os.environ.get("ProgramFiles(x86)","C:/Program Files (x86)"))/"Inno Setup 6"/"ISCC.exe")
    if Path(iscc).exists():subprocess.run([iscc,"build-tools/windows.iss"],check=True)
else:
    arch="arm64" if platform.machine()=="arm64" else "intel"
    staging=root/"build"/"dmg";staging.mkdir(exist_ok=True)
    subprocess.run(["ditto","dist/RouteDesk.app",str(staging/"RouteDesk.app")],check=True)
    if not (staging/"Applications").is_symlink():(staging/"Applications").symlink_to("/Applications")
    subprocess.run(["hdiutil","create","-ov","-format","UDZO","-volname","RouteDesk","-srcfolder",str(staging),
                    str(release/f"RouteDesk-0.1.0-macos-{arch}.dmg")],check=True)
