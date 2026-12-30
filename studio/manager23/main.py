"""GFX Camera Studio / local Windows desktop. GPL-2.0-only."""
from __future__ import annotations
import os
import sys
import logging
from pathlib import Path
import traceback
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from threading import Event

from PySide6.QtCore import QObject,QTimer,QEvent,Qt,Signal,Slot,QUrl
from PySide6.QtGui import QColor,QFontDatabase,QDesktopServices,QPalette,QFont
from PySide6.QtWidgets import QApplication,QMainWindow
import lab
import store
from ui import *


class Completion(QObject):
    done=Signal(int,object,object)
    progress=Signal(int,str)


class Main(QMainWindow):
    def __init__(self,lib=None,pages=None,testing=False):
        super().__init__()
        self.testing=testing
        self.issues=[]
        self.lib=lib or store.Library()
        self.workers=ThreadPoolExecutor(3,thread_name_prefix="GFX")
        self.serial=ThreadPoolExecutor(1,thread_name_prefix="GFX-export")
        self.jobs={}
        self.ids=count()
        self.br=Completion(self)
        self.br.done.connect(self.finish,Qt.ConnectionType.QueuedConnection)
        self.br.progress.connect(self.progress,Qt.ConnectionType.QueuedConnection)
        self.media_root=None
        self.title="GFX Camera Studio"
        self.setWindowTitle(self.title+"    /    GFX100S    ·    "+lab.VERSION)
        self.setWindowIcon(QIcon(brand(96)))
        self.setMinimumSize(1000,654)
        self.notice=""
        self.small=None
        root=QWidget()
        root.setObjectName("body")
        self.setCentralWidget(root)
        lines=layout(root,V,gap=0)
        up=QHBoxLayout()
        up.setSpacing(0)
        lines.addLayout(up,1)
        self.side,menu=box((12,20,12,16),5,"sidebar")
        self.side.setFixedWidth(174)
        up.addWidget(self.side)
        logo=label()
        logo.setPixmap(brand(35))
        self.letters=QWidget()
        b=layout(self.letters,V,gap=0)
        b.addWidget(label("GFX","brand"))
        b.addWidget(label("CAMERA STUDIO","tag"))
        menu.addLayout(row(4,logo,self.letters,None,gap=9))
        menu.addSpacing(23)
        self.tags=[]
        self.keys=QButtonGroup(self)
        self.keys.setExclusive(True)
        self.stack=QStackedWidget()
        up.addWidget(self.stack,1)
        if pages is None:
            from darkroom import Darkroom
            from collection import Films
            from design import Design
            from media import Gallery
            from diagnostics import Diagnosis
            from usb import Camera
            from device import Maintenance
            pages=[("影像暗房","lab",Darkroom),("胶片库","lut",Films),("肩屏设计","wall",Design),
                   ("照片管理","media",Gallery),("USB 联机","usb",Camera),("拍摄日志","logs",Diagnosis),
                   ("版本与备份","boot",Maintenance)]
        self.registry=pages
        self.by_name={}
        self.nav=[]
        for index,(title,ic,constructor) in enumerate(pages):
            if index in (0,3):
                if index:menu.addSpacing(14)
                heading=label("   创作" if index==0 else "   相机","section")
                heading.setFixedHeight(23)
                self.tags.append(heading)
                menu.addWidget(heading)
            b=btn("  "+title,ic=ic,kind="nav",tip=title)
            b.setCheckable(True)
            b.setIconSize(QSize(19,19))
            b.toggled.connect(lambda selected,item=b,key=ic:item.setIcon(icon(key,"#ff936c" if selected else "#a7afb9")))
            self.keys.addButton(b,index)
            self.nav.append(b)
            menu.addWidget(b)
            self.by_name[ic]=index
            self.stack.addWidget(QWidget())
        self.pages={}
        self.keys.idClicked.connect(self.switch)
        menu.addStretch(1)
        self.bottom=QWidget()
        info=layout(self.bottom,V,m=(7,10,7,1),gap=6)
        info.addWidget(rule())
        info.addSpacing(8)
        info.addLayout(row(label("GFX100S","strong"),None,btn("",self.guide,"info","plain","使用说明")))
        info.addWidget(label("SD 版   "+lab.VERSION,"sub"))
        menu.addWidget(self.bottom)
        self.bar,bottom=box((15,4,18,4),10,"status",H)
        lines.addWidget(self.bar)
        self.bar.setFixedHeight(33)
        self.lamp=label("●","ok")
        bottom.addWidget(self.lamp)
        self.summary=Elide("","footer")
        bottom.addWidget(self.summary,1)
        self.meter=QProgressBar()
        self.meter.setFixedWidth(105)
        self.meter.setFixedHeight(5)
        self.meter.setTextVisible(False)
        self.meter.setRange(0,0)
        self.meter.hide()
        bottom.addWidget(self.meter)
        self.footer=label("本机工作区    /    "+lab.VERSION,"sub")
        bottom.addWidget(self.footer)
        self.say("本机工作区已打开，原片和测试卡保持原状。")
        self.switch(0)
        screen=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1556,max(1040,screen.width()-80)),min(982,max(676,screen.height()-76)))
        if not testing:
            sys.excepthook=self.exception

    def exception(self,kind,value,tb):
        if issubclass(kind,KeyboardInterrupt):return
        logging.error("Unhandled UI error",exc_info=(kind,value,tb))
        self.error(value)

    def guide(self):
        path=lab.HERE/"使用说明.html"
        if path.is_file():QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:self.say("机内使用说明位于版本与备份页。")

    def show_location(self,path):
        p=Path(path).resolve(strict=True)
        if not p.is_dir():p=p.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def resizeEvent(self,e):
        super().resizeEvent(e)
        small=self.width()<1224
        if self.small==small:return
        self.small=small
        self.side.setFixedWidth(72 if small else 174)
        self.letters.setHidden(small)
        self.bottom.setHidden(small)
        for item in self.tags:item.setHidden(small)
        for i,b in enumerate(self.nav):
            b.setText("" if small else "  "+self.registry[i][0])

    def get(self,key):
        i=self.by_name[key]
        if key not in self.pages:
            pg=self.registry[i][2](self)
            self.pages[key]=pg
            was=self.stack.widget(i)
            self.stack.removeWidget(was)
            was.deleteLater()
            self.stack.insertWidget(i,pg)
        return self.pages[key]

    def switch(self,index):
        if isinstance(index,str):index=self.by_name[index]
        pg=self.get(self.registry[index][1])
        self.keys.button(index).setChecked(True)
        self.stack.setCurrentWidget(pg)
        self.say(self.registry[index][0]+"    /    "+("相机未主动连接。请选择需要的 USB 操作。" if self.registry[index][1]=="usb" else
                 "本机草稿与测试卡分别保存。" if self.registry[index][1] in ("wall","boot","lut") else
                 "只在本机处理，保留原始文件。"))
        pg.activate()
        return pg

    def say(self,text):
        self.notice=str(text)
        if not self.jobs:self.summary.setText(text)

    def error(self,err):
        self.issues.append(str(err))
        self.say("未完成  ·  "+str(err))
        if self.testing:return
        msg=QMessageBox(self)
        msg.setWindowTitle("GFX Camera Studio")
        msg.setTextFormat(Qt.TextFormat.PlainText)
        msg.setText(str(err)[:1200] or type(err).__name__)
        msg.addButton("知道了",QMessageBox.ButtonRole.AcceptRole)
        msg.exec()

    def _sync(self):
        if self.jobs:
            self.summary.setText("   ·   ".join(j[0] for j in self.jobs.values()))
        else:
            self.summary.setText(self.notice)
        self.meter.setVisible(bool(self.jobs))
        self.lamp.setStyleSheet("color:" + (ACCENT if self.jobs else "#8cd9bd"))
        # Do not allow a second card, USB or editing operation to alter a
        # resource set while it is being read back or restored.
        self.stack.setEnabled(not self.busy("card"))
        self.side.setEnabled(not self.busy("card"))

    def busy(self,key):
        return bool(key) and any(v[3]==key for v in self.jobs.values())

    def run(self,caption,work,done=None,*,fail=None,key=None,long=False,progress=False):
        if key=="card" and self.jobs:
            self.say("请先停止 USB 取景或等待当前任务结束。")
            if not self.testing:QMessageBox.information(self,"资源正在使用",self.notice)
            return False
        if self.busy(key):
            self.say("同一操作正在进行，请稍候。")
            return False
        ident=next(self.ids)
        self.jobs[ident]=[caption,done,fail,key]
        self._sync()
        def execute():
            value=None
            err=None
            try:
                if progress: value=work(lambda text:self.br.progress.emit(ident,text))
                else: value=work()
            except Exception as ex:
                logging.info("Task %s failed",caption,exc_info=True)
                err=ex
            self.br.done.emit(ident,value,err)
        (self.serial if long else self.workers).submit(execute)
        return True

    @Slot(int,str)
    def progress(self,ident,caption):
        if ident in self.jobs:
            self.jobs[ident][0]=caption
            self._sync()

    @Slot(int,object,object)
    def finish(self,ident,value,err):
        info=self.jobs.pop(ident,None)
        if not info:return
        _,done,fail,_=info
        self._sync()
        try:
            if err is not None:
                (fail or self.error)(err)
            elif done:done(value)
        except Exception as exc:
            logging.exception("Unable to present result")
            self.error(exc)

    def closeEvent(self,event):
        if self.jobs:
            for p in self.pages.values():
                if hasattr(p,"request_stop"):p.request_stop()
            event.ignore()
            self.summary.setText("正在收尾，请在工作完成后再关闭窗口。")
            return
        if not self.testing:
            if any(getattr(p,"dirty",False) for p in self.pages.values()):
                if not confirm(self,"未存入草稿","肩屏有尚未存入草稿的调整。关闭窗口将舍弃这些调整。","舍弃并关闭"):
                    event.ignore()
                    return
        self.workers.shutdown(wait=False)
        self.serial.shutdown(wait=False)
        event.accept()


def configure(app):
    if not QFontDatabase.families():
        fonts=Path(os.getenv("WINDIR","C:/Windows"))/"Fonts"
        for name in ("msyh.ttc","msyhbd.ttc","segoeui.ttf","segoeuib.ttf","consola.ttf"):
            if (fonts/name).is_file():
                QFontDatabase.addApplicationFont(str(fonts/name))
    app.setApplicationName("GFX Camera Studio")
    app.setOrganizationName("GFX Studio")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI",10))
    pal=QPalette()
    for role,col in (("Window","#15171a"),("WindowText",INK),("Base","#181a1f"),("Text",INK),
                     ("Button","#252930"),("ButtonText",INK),("Link",ACCENT),
                     ("Highlight","#654334"),("HighlightedText",INK),("PlaceholderText",DIM)):
        pal.setColor(getattr(QPalette.ColorRole,role),QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(theme())


def start():
    app=QApplication(sys.argv)
    configure(app)
    try:
        lib=store.Library()
        from logging.handlers import RotatingFileHandler
        file=RotatingFileHandler(lib.root/"studio.log",maxBytes=1048576,backupCount=2,encoding="utf8")
        logging.basicConfig(level=logging.INFO,handlers=[file],format="%(asctime)s %(levelname)s %(message)s")
        window=Main(lib)
        window.show()
        if len(sys.argv)>1 and Path(sys.argv[1]).suffix.lower() in lab.PHOTO_EXT:
            window.get("lab").load(sys.argv[1])
    except Exception as error:
        logging.exception("Unable to start Studio")
        QMessageBox.critical(None,"GFX Camera Studio",str(error))
        return 1
    return app.exec()


if __name__=="__main__":
    raise SystemExit(start())
