"""Layout smoke and screenshot fixtures. No input events. No camera access."""
import os,sys,tempfile,time,traceback
os.environ["QT_QPA_PLATFORM"]="offscreen"
from pathlib import Path
import main,lab,store

registry=[
    ("影像暗房","lab","darkroom","Darkroom"),("胶片库","lut","collection","Films"),
    ("肩屏设计","wall","design","Design"),("照片管理","media","media","Gallery"),
    ("USB 联机","usb","usb","Camera"),("拍摄日志","logs","diagnostics","Diagnosis"),
    ("版本与备份","boot","device","Maintenance")]


def wait(app,w,minimum=.18):
    deadline=time.monotonic()+30
    goal=time.monotonic()+minimum
    while w.jobs or time.monotonic()<goal:
        app.processEvents()
        if time.monotonic()>deadline:raise TimeoutError(w.jobs)
        time.sleep(.008)
    for _ in range(4):app.processEvents()
    assert not w.issues,w.issues


def load_pages(unfinished=False):
    pages=[]
    for title,key,mod,name in registry:
        if unfinished and not (lab.HERE/(mod+".py")).is_file():
            cls=lambda app:main.Page(app,"","")
        else:cls=getattr(__import__(mod),name)
        pages.append((title,key,cls))
    return pages


def check(keys,width=1366,height=768,unfinished=True,save=True):
    app=main.QApplication.instance() or main.QApplication([])
    main.configure(app)
    assert app.platformName()=="offscreen"
    dest=lab.FIELD/"examples"/"Studio"
    if save:dest.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix="gfx-layout-") as td:
        win=main.Main(store.Library(Path(td)/"scratch"),load_pages(unfinished),testing=True)
        win.resize(width,height)
        win.show()
        wait(app,win,.7)
        for key in keys:
            pg=win.switch(key)
            wait(app,win)
            if key=="lab":assert pg.rendered is not None
            assert win.width()==width and win.height()==height,(key,win.size())
            if save:assert win.grab().save(str(dest/f"{key}-{width}.png"))
            print(key,pg.width(),pg.height(),pg.minimumSizeHint())
        assert not win.jobs and not win.issues
        win.close()


if __name__=="__main__":
    W,H=map(int,sys.argv[1:3])
    check(sys.argv[3:] or [k[1] for k in registry],W,H,bool(sys.argv[3:]))
