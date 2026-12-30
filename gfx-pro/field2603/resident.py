"""Compile the checked-out GFX PRO sources into an isolated local directory."""
from pathlib import Path
from datetime import datetime
import os, sys, json, subprocess
sys.path.append(str(Path(__file__).resolve().parent.parent/"field26"))
import layout

HERE=Path(__file__).resolve().parent
PRO=HERE.parent
ROOT=PRO.parent
VERSION='0.26.03'
WORK=ROOT/'output'/VERSION
TOOLS=ROOT/'.tools'
NDK=Path(os.environ.get('GFX_NDK', TOOLS/'android-ndk-r27d')).resolve()/'toolchains/llvm/prebuilt/windows-x86_64/bin'
DAT=ROOT/'inputs/GXUP0004.DAT'
VENDOR=PRO/'field25/cinema/vendor/gfx100s'
R34=PRO/'field25/r34/gfx100s-firmware-main'
GROUPS=('menus','hwlut','card_files','gfxp_hdf','gfxp_capture')

def require(x,what):
    if not x: raise ValueError(what)

def new():
    job=WORK/datetime.now().strftime('run-%Y%m%d-%H%M%S-%f')
    job.mkdir(parents=True)
    return job

def make(job):
    src=ROOT/'camera'
    env=dict(os.environ,PATH=str(NDK)+os.pathsep+os.environ['PATH'],
             TEMP=str(job),TMP=str(job),PYTHONDONTWRITEBYTECODE='1')
    env.pop('GFXP_BB_SAMPLES',None)
    args=[sys.executable,'-B','-X','utf8','-u','patch.py','--input',DAT,'--features',','.join(GROUPS),
          '--output',job/'kit','--toolchain-dir',NDK,'--loader-dir',VENDOR/'third_party/fujimod',
          '--offline','--keep-build']
    subprocess.run(args,cwd=src,env=env,check=True)
    meta=json.loads((job/'kit/resident.json').read_text('utf8'))
    require(set(meta['features'])=={'core',*GROUPS},'group ownership drift')
    return meta
