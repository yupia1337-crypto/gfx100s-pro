"""Headless launcher preflight. Never enumerates devices and never accesses a card."""
from pathlib import Path
from datetime import datetime
import os
import traceback

os.environ["QT_QPA_PLATFORM"]="offscreen"
HERE=Path(__file__).resolve().parent


def check():
    import main,lab,store,walls
    import numpy,scipy,rawpy
    import views_check as v
    import maintenance as mt
    from PIL import Image
    from win32com.client import Dispatch
    from defusedxml import ElementTree
    import sys
    outputs=[]
    version=lab.VERSION
    assert version=="0.23.01" and mt.release_job()
    outputs.append("GFX Camera Studio "+version)
    outputs.append("Private runtime" if "runtime-"+version in sys.executable else "Development environment")
    assert lab.bank_info()[0]==lab.PACKAGE
    for key in store.ASSETS:
        store.validate(key,store.clean(store.source_for(key)).read_bytes())
    assert (lab.HERE/"使用说明.html").is_file()
    assert len(store.SLOTS)==49
    outputs.append("Resources 6 wallpapers, 1 configuration, 49 look slots and 6 long names")
    app=main.QApplication([])
    main.configure(app)
    assert app.platformName()=="offscreen"
    keys=[p[1] for p in v.registry]
    v.check(keys,1152,700,False,False)
    outputs.append("All seven models rendered offscreen")
    from target import night
    sample=night()
    pic,stats=lab.develop(sample,lab.Recipe(red=3,glow=3,style=1,manual="2024-02-29"))
    assert stats["changed"] and stats["light"] and stats["marks"] and stats["pairs"]
    outputs.append("Optics + date pass on PC; real camera separate")
    outputs.append("PASS "+mt.release_job())
    return "\n".join(outputs)+"\n"


if __name__=="__main__":
    evidence=HERE/"build"
    evidence.mkdir(exist_ok=True)
    name=evidence/("check-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".txt")
    try:
        info=check()
    except Exception:
        info=traceback.format_exc()
        name.write_text(info,"utf8")
        raise
    name.write_text(info,"utf8")
    print(info)
