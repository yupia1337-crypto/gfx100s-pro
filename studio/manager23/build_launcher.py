"""Build the Windows launcher and the multi-size application icon."""
import io
from pathlib import Path
import os
import subprocess
import tempfile
os.environ["QT_QPA_PLATFORM"]="offscreen"
import main
from ui import brand
from PIL import Image
from PySide6.QtCore import QBuffer,QIODevice

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
APP=ROOT/"GFX Camera Studio.exe"


def build():
    app=main.QApplication([])
    b=QBuffer()
    if not b.open(QIODevice.OpenModeFlag.WriteOnly):raise RuntimeError("ICO")
    if not brand(128).save(b,"PNG"):raise RuntimeError("ICO paint")
    ico=HERE/"camera.ico"
    with Image.open(io.BytesIO(bytes(b.data()))) as im:
        im.convert("RGBA").save(ico,format="ICO",sizes=[(s,s) for s in (16,20,24,32,40,48,64,96,128,256)])
    csc=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not csc.is_file():raise RuntimeError("Windows .NET Framework C# compiler missing")
    with tempfile.TemporaryDirectory(dir=ROOT,prefix="gfx-build-") as td:
        out=Path(td)/APP.name
        subprocess.run([str(csc),"/nologo","/codepage:65001","/target:winexe",
            "/r:System.Windows.Forms.dll","/optimize+","/platform:anycpu","/out:"+str(out),
            "/win32icon:"+str(ico),str(HERE/"Launcher.cs")],check=True)
        if not out.is_file() or not out.stat().st_size:raise RuntimeError("Missing application")
        if APP.is_symlink() or (APP.exists() and APP.stat().st_nlink!=1):
            raise RuntimeError("Existing executable is linked")
        out.replace(APP)
    print("Built",APP.name,APP.stat().st_size,"bytes")

if __name__=="__main__":build()
