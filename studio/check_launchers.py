"""Read-only offscreen startup and write-guard checks. No keyboard or pointer events."""
from pathlib import Path
import os
import runpy
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
IMPORT = ROOT/'gfx-pro/import'
REVERT = ('1.03.00','1.02.02')


def check_guard(version):
    # Import fresh, using the entry script's own search order and no GUI loop.
    if version in REVERT:
        start=HERE/'rollback'/version/'restore_ui.py'
        sys.path[0]=str(start.parent)
        window=runpy.run_path(str(start))['saved']
    else:
        assert version=='current'
        window=runpy.run_path(str(HERE/'studio.py'))
    store=window['slots']
    assert Path(store.__file__).resolve()==HERE/'slot_store.py'
    assert store.STUDIO_VERSION=='1.04.01'
    assert window['Studio'].save_slot.__globals__['slots'] is store
    assert window['SlotDialog'].browse.__globals__['slots'] is store
    from test_import import ImportTest, slots
    assert store is slots
    result=unittest.TestResult()
    ImportTest('test_diagnostic_and_experimental_banks_stay_read_only').run(result)
    assert result.testsRun==1 and result.wasSuccessful() and not result.skipped, result.errors+result.failures
    print('PASS',version,'uses current slot guard, diagnostic bank preserved in a disposable project')


def main():
    if not __debug__ or os.name!='nt':
        raise RuntimeError('Requires Windows with assertions enabled')
    if len(sys.argv)==3 and sys.argv[1]=='--guard':
        check_guard(sys.argv[2])
        return
    env=dict(os.environ,QT_QPA_PLATFORM='offscreen',PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')
    for key in ('PYTHONPATH','PYTHONHOME','PYTHONOPTIMIZE','PYTHONSAFEPATH'):
        env.pop(key,None)
    for version in ('current',*REVERT):
        subprocess.run([sys.executable,'-B','-X','utf8',str(Path(__file__).resolve()),'--guard',version],
                       check=True,cwd=ROOT,env=env,timeout=60)
    entries=[ROOT/'GFX Color Studio.exe',IMPORT/'GFX Color Studio.exe']
    entries.extend(IMPORT/f'GFX Color Studio {v}.exe' for v in (*REVERT,'1.04.00','1.04.01'))
    entries.extend(IMPORT/f'GFX Color Studio {v} rollback.cmd' for v in REVERT)
    with tempfile.TemporaryDirectory(prefix='studio-launch-') as tmp:
        for i,entry in enumerate(entries):
            if not entry.is_file() or entry.resolve()!=entry:
                raise FileNotFoundError(entry)
            output=Path(tmp)/str(i)
            args=[str(entry),'--layout-check']
            expected={'layout-check.png','slot.png'}
            if entry.suffix=='.cmd':
                args=[os.environ['COMSPEC'],'/d','/c','call',*args]
            else:
                expected.add('rolls.png')
            subprocess.run(args,cwd=ROOT,check=True,env=dict(env,GFX_LAYOUT_DIR=str(output)),
                           creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,timeout=60)
            assert {p.name for p in output.iterdir() if p.stat().st_size>0}==expected
            print('PASS offscreen',entry.relative_to(ROOT),flush=True)


if __name__=='__main__':
    main()
