"""Prepare a private, offline Windows runtime from the current working environment.
Only local application dependencies are staged. No network, system installer or
machine-wide PATH changes are required. Run from studio/.venv/Scripts/python.exe.
"""
from pathlib import Path
from importlib.util import find_spec
from importlib.metadata import distribution
import os
import sys
import shutil
import subprocess
import json

HERE=Path(__file__).resolve().parent
VERSION="0.23.01"
RUNTIME=HERE/("runtime-"+VERSION)
IGNORE={"__pycache__","tests","test","benchmarks","demos","idlelib","ensurepip",
        "tkinter","turtledemo","venv","pydoc_data","site-packages","__pypackages__","distutils"}
def copy(src,dst):
    if not src.is_file() or src.is_symlink() or dst.exists():raise FileNotFoundError(str(src))
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dst)

def files(src,dst):
    for location,dirs,names in os.walk(src,followlinks=False):
        dirs[:]=[k for k in dirs if k not in IGNORE and not (Path(location)/k).is_junction()]
        for n in names:
            p=Path(location)/n
            if p.suffix.lower() not in (".pyc",".pyo",".lib",".exp",".h",".pdb",".pyi",".rst",".whl",".bat"):
                copy(p,dst/p.relative_to(src))

def license_notes(dst,names):
    info={}
    for name in names:
        pkg=distribution(name)
        info[name]=pkg.version
        base=Path(pkg.locate_file(""))
        for folder in base.glob("*.dist-info"):
            if folder.name.partition("-")[0].lower()!=name.lower().replace("-","_"): continue
            target=dst/folder.name
            for f in folder.iterdir():
                if f.is_dir() and f.name.lower() in ("licenses","license"):files(f,target/f.name)
                if f.is_file() and f.name.upper().startswith(("LICENSE","LICENCE","NOTICE","COPYING","METADATA")):
                    copy(f,target/f.name)
    return info

def root(name):
    return Path(find_spec(name).origin).parent

def build():
    if os.name!="nt" or sys.version_info[:2]!=(3,14):
        raise EnvironmentError("Requires 64-bit CPython 3.14 on Windows")
    prefix=Path(sys.base_prefix)
    RUNTIME.mkdir()
    for name in ("python.exe","pythonw.exe","python3.dll","python314.dll","vcruntime140.dll","vcruntime140_1.dll","LICENSE.txt"):
        copy(prefix/name,RUNTIME/name)
    files(prefix/"Lib",RUNTIME/"Lib")
    for f in (prefix/"DLLs").iterdir():
        if f.is_file() and f.suffix in (".pyd",".dll") and not f.name.startswith(("_test","_tk","tk8","tcl8")):
            copy(f,RUNTIME/"DLLs"/f.name)
    site=RUNTIME/"Lib/site-packages"
    for name in ("numpy","PIL","scipy","tifffile","rawpy","defusedxml","shiboken6"):
        source=root(name)
        files(source,site/name)
        libs=source.with_name(name+".libs")
        if libs.exists():files(libs,site/libs.name)
    qt=root("PySide6")
    for key in ("Core","Gui","Widgets","Svg"):
        for n in ("Qt6"+key+".dll","Qt"+key+".pyd"):copy(qt/n,site/"PySide6"/n)
    for n in ("pyside6.abi3.dll","__init__.py","msvcp140.dll","msvcp140_1.dll","msvcp140_2.dll",
              "msvcp140_codecvt_ids.dll","vcruntime140_1.dll","vcruntime140.dll","concrt140.dll","dxcompiler.dll","dxil.dll"):
        if (qt/n).is_file():copy(qt/n,site/"PySide6"/n)
    for n in ("platforms/qwindows.dll","platforms/qoffscreen.dll","styles/qmodernwindowsstyle.dll",
              "imageformats/qjpeg.dll","imageformats/qico.dll","imageformats/qgif.dll","imageformats/qsvg.dll",
              "iconengines/qsvgicon.dll"):
        if (qt/"plugins"/n).is_file():copy(qt/"plugins"/n,site/"PySide6/plugins"/n)
    for n in ("qtbase_zh_CN.qm","qt_zh_CN.qm"):
        if (qt/"translations"/n).is_file():copy(qt/"translations"/n,site/"PySide6/translations"/n)
    w=root("win32api").parent
    files(w/"win32com",site/"win32com")
    files(w/"win32/lib",site/"win32/lib")
    for name in ("pythoncom.py","pywin32_system32/pythoncom314.dll","pywin32_system32/pywintypes314.dll",
                 "win32/win32api.pyd","win32/win32event.pyd","win32/win32gui.pyd","win32/win32process.pyd",
                 "win32/_win32sysloader.pyd","win32/win32timezone.py","win32/win32file.pyd",
                 "win32/win32security.pyd","win32/win32trace.pyd"):
        if (w/name).exists():copy(w/name,site/name)
    # CPython on Windows resolves dependent DLLs by application directory,
    # independently of sys.path. No per-user .pth bootstrap is required.
    for n in ("pythoncom314.dll","pywintypes314.dll"):
        copy(w/"pywin32_system32"/n,RUNTIME/n)
    versions=license_notes(site,["numpy","scipy","pillow","PySide6-Essentials","shiboken6",
                                  "rawpy","tifffile","pywin32","defusedxml"])
    paths=[".","DLLs","Lib","Lib/site-packages","Lib/site-packages/win32","Lib/site-packages/win32/lib",
           "Lib/site-packages/pywin32_system32","..","../.."]
    (RUNTIME/"python314._pth").write_text("\n".join(paths)+"\n","ascii")
    (RUNTIME/"dependencies.json").write_text(json.dumps(versions,indent=2)+"\n","utf8")
    print("Runtime staged",round(sum(p.stat().st_size for p in RUNTIME.rglob("*") if p.is_file())/1048576,1),"MiB")

def check():
    code=('import sys,ctypes,numpy,win32api,pythoncom,PIL,rawpy,scipy,shiboken6,win32com.client,defusedxml,'
          'tifffile,pywintypes,main,lab,looks,connect,store,observe;'
          'from PySide6 import QtCore,QtGui,QtWidgets,QtSvg;from scipy.interpolate import PchipInterpolator;'
          'assert sys.flags.isolated and sys.flags.no_site;'
          'assert all("AppData" not in p for p in sys.path);'
          'print("Private Python imports OK",lab.VERSION,"/ FX work bytes",lab._lib().lab_capacity())')
    res=subprocess.run([str(RUNTIME/"python.exe"),"-B","-X","utf8","-c",code],
                   cwd=RUNTIME,capture_output=True,encoding="utf8",creationflags=subprocess.CREATE_NO_WINDOW)
    print(res.stdout or res.stderr)
    res.check_returncode()

if __name__=="__main__":
    if "--check" not in sys.argv:build()
    check()
