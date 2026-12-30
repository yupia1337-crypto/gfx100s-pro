"""Personal GFX PRO application and versioned local work tree."""
from pathlib import Path
from datetime import datetime
import os, sys, json, shutil, subprocess, re
sys.path.append(str(Path(__file__).resolve().parent.parent/"field26"))
import layout

HERE=Path(__file__).resolve().parent
PRO=HERE.parent
ROOT=PRO.parent
VERSION='0.26.02'
BASE=PRO/'work/0.26.01/run-20261230-165143-583560'
WORK=PRO/'work'/VERSION
TOOLS=ROOT/'firmware/tools'
NDK=TOOLS/'android-ndk-r27d/toolchains/llvm/prebuilt/windows-x86_64/bin'
DAT=ROOT/'inputs/GXUP0004.DAT'
VENDOR=PRO/'field25/cinema/vendor/gfx100s'
R34=PRO/'field25/r34/gfx100s-firmware-main'
GROUPS=('menus','hwlut','card_files','gfxp_hdf','gfxp_capture')

def require(x,what):
    if not x: raise ValueError(what)

def new():
    require((BASE/'build_check-verified.txt').read_text('utf8').strip().endswith('PASS BUILD / '+BASE.name),'no parent acceptance')
    job=WORK/datetime.now().strftime('run-%Y%m%d-%H%M%S-%f')
    job.mkdir(parents=True)
    print(job.name,flush=True)
    return job

def make(job,parts):
    src=job/'src'
    shutil.copytree(BASE/'src',src,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ('packer/gfxp_page.py','payload/src/pro_menu_cancel.inc'):
        layout.change(src/name,[('DIAG 0.26.01','DIAG '+VERSION)])
    for part in parts:
        __import__(part).apply(src)
    env=dict(os.environ, PYTHONPATH=os.pathsep.join(map(str,(TOOLS/'python',src))),
             PATH=str(NDK)+os.pathsep+os.environ['PATH'],PYTHONUTF8='1',
             TEMP=str(job),TMP=str(job),PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONOPTIMIZE',None)
    env.pop('GFXP_BB_SAMPLES',None)
    args=[sys.executable,'-B','-X','utf8','patch.py','--input',DAT,'--features',','.join(GROUPS),
          '--output',job/'kit','--offline','--keep-build']
    result=subprocess.run(args,cwd=src,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf8',errors='replace')
    log='\n'.join(s for s in result.stdout.splitlines() if not re.search('sha[0-9-]|crc|hash|digest|[0-9a-f]{12,}',s,re.I))
    (job/'compile.txt').write_text(log+'\n','utf8')
    if result.returncode:
        print(log[-1800:])
        raise RuntimeError('Resident build failed')
    meta=json.loads((job/'kit/resident.json').read_text('utf8'))
    require(set(meta['features'])=={'core',*GROUPS},'group ownership drift')
    print('resident',len(meta['words']),[i['size'] for i in meta['regions']],flush=True)
    return meta

if __name__=='__main__':
    make(new(),sys.argv[1:])
