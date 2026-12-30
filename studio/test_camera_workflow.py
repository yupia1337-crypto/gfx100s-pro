"""Real RAF decode + controlled photo pair + sLUTy fit + six-slot host reader.
Uses only local samples and a temporary folder. Does not open a physical card.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
from unittest.mock import patch

os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
import numpy as np
import tifffile
import looks as L
import slot_store

def check():
    raw = L.HOME/'samples'/'4495.RAF'
    reader = L.HOME.parent/'camera-lut'/'build'/'test_named.exe'
    if not raw.is_file() or not reader.is_file():
        raise FileNotFoundError('Need raw.pixls.us #4495 and the compiled camera-lut host reader.')
    img = L.read_photo(raw)
    print('GFX100S decoded preview:',img.shape)
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        target = base/'reference.tif'
        # A known grade with cross-channel mixing for repeatable regression only.
        grade = img @ np.array([[.84,.02,.03],[.07,.87,.02],[.03,.04,.85]])+[.035,.02,.05]
        tifffile.imwrite(target,np.rint(grade*65535).astype('uint16'),photometric='rgb')
        learned,n = L.learn([(raw,target)])
        predicted = L.apply(learned,img[::4,::4])
        mae = float(np.abs(predicted-grade[::4,::4]).mean())
        print('Fitted nodes:',n,'mean absolute error on training scene:',round(mae,6))
        if mae > 0.005:
            raise ValueError('Regression: recovered grade too far from target')
        bank=base/'LUTS'
        shutil.copytree(L.BANK,bank)
        card=base/'card'
        shutil.copytree(bank,card/'LUTS')
        with patch.object(L,'BANK',bank),patch.object(L,'CARD',card),patch.object(L,'HOME',base):
            L.save_style(learned,'Test')
            for p in (bank,card/'LUTS'):
                np.testing.assert_allclose(L.read_cube(p/'MyStyle.cube'),learned,atol=1e-6)
            assert len(list((base/'history').glob('*.cube')))==2
        subprocess.run([str(reader),'LUTS'],cwd=card,check=True)
        arm=L.HOME.parent/'camera-lut'/'tests'/'arm_named.py'
        python=os.environ.get('GFX_ARM_PYTHON',os.sys.executable)
        kit = os.environ.get("GFX_IMPORT_KIT")
        options = []
        if kit:
            kit = Path(kit).resolve(strict=True)
            arm=slot_store.arm_suite(kit)
            print("GFX PRO candidate:",kit,flush=True)
            options = ["--build",str(kit),"--slots","ab"]
            # Exercise the current Studio sync path, in a fresh temporary card.
            demo = base/"modern"/"card"
            shutil.copytree(L.BANK,demo/"LUTS")
            with patch.multiple(slot_store, OUTPUT=base/"export"/"LUTS", DEFAULT=demo/"LUTS",
                                HISTORY=base/"backups"):
                files,backup = slot_store.save("MyStyle",learned,"GFX100S RAF test",demo)
                assert backup and (backup/"sync-MyStyle.cube").exists()
                for file in files:
                    np.testing.assert_allclose(L.read_cube(file),learned,atol=1e-6)
            card = demo
            subprocess.run([str(reader),'LUTS'],cwd=card,check=True)
        subprocess.run([python,'-X','utf8','-B',str(arm),'--luts',str(card/'LUTS'),*options],check=True)
    print('End-to-end host check passed. No user files changed.')

if __name__=='__main__':
    check()

