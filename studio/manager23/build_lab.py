"""Build the camera's optical kernels for Studio without a runtime compiler."""
from pathlib import Path
import subprocess
import tempfile
import os
import shutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HEADERS = ROOT/"gfx-pro/field2301"
TOOLS = ROOT/"firmware/tools/android-ndk-r27d/toolchains/llvm/prebuilt/windows-x86_64/bin"


def build():
    target = HERE/"gfx_studio_fx.dll"
    job=(HERE/"candidate.txt").read_text("ascii").strip()
    baseline=ROOT/"gfx-pro/work/0.23.01"/job/"src/payload/src"
    for a,b in (("render_optics.h","render_optics.h"),("render_stamp.h","render_stamp.h")):
        if (baseline/a).read_bytes() != (HEADERS/b).read_bytes():
            raise ValueError(f"Sync {a} and {b} before building both targets.")
    with tempfile.TemporaryDirectory(dir=HERE,prefix="lab_build_") as tmp:
        def run(name,*options):
            subprocess.run([TOOLS/(name+".exe"),*options],cwd=tmp,check=True,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
                           env=dict(os.environ,TEMP=tmp,TMP=tmp),timeout=75)
        run("clang","--target=x86_64-pc-windows-msvc","-std=c11","-O2","-ffreestanding",
            "-fno-builtin","-fno-stack-protector","-I",HEADERS,"-Wall","-Wextra","-Werror",
            "-c",HERE/"lab_core.c","-o","lab.obj")
        run("ld.lld","-flavor","link","/dll","/noentry","/nodefaultlib","/out:gfx_studio_fx.dll","lab.obj")
        os.replace(Path(tmp)/target.name,target)
    print(f"Built {target.name} / {target.stat().st_size} bytes")


if __name__=="__main__":
    build()
