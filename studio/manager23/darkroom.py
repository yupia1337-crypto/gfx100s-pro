"""The non-destructive development page and batch renderer."""
from __future__ import annotations
from pathlib import Path
from threading import Event
from datetime import date
from dataclasses import replace
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QInputDialog
from ui import *
from viewer import Histogram,Photo,ZoomBar
import lab
import target
import store


class Darkroom(Page):
    def __init__(self,main):
        super().__init__(main,"影像暗房","本机渲染")
        self.busy=False
        self.block=True
        self.generation=0
        self.stage=0
        self.path=None
        self.pic=None
        self.rendered=None
        self.day=""
        self.stop=Event()
        self.last_recipe=None
        self.actions.addWidget(btn("打开照片",self.select,"folder"))
        self.actions.addWidget(btn("批量导出",self.batch))
        self.save=btn("导出 JPEG",self.export,"export","primary")
        self.save.setEnabled(False)
        self.actions.addWidget(self.save)
        self.left=QVBoxLayout()
        self.left.setSpacing(10)
        self.content.addLayout(self.left,1)
        self.viewer=Photo("正在准备测试光源…",True)
        self.viewer.mode(2)
        self.viewer.dropped.connect(self.load)
        self.compare=Segments(["原片","效果","对比"],2)
        self.compare.setFixedWidth(174)
        self.compare.changed.connect(self.viewer.mode)
        self.filename=Elide("光源测试图","strong")
        self.sample=btn("测试图",self.load_scene,"sun","plain","使用内置光源测试图")
        self.left.addLayout(row(self.sample,(self.filename,1),self.compare,4,ZoomBar(self.viewer)))
        self.left.addWidget(self.viewer,1)
        self.note=Elide("拖入照片，拉动竖线比较原片和效果。","muted")
        self.detail=label("","sub")
        self.left.addLayout(row((self.note,1),self.detail))
        self.cancel=btn("停止批量",self.request_stop,"stop","plain")
        self.cancel.hide()
        self.left.addWidget(self.cancel)
        foot,l=box(12,10)
        self.hist=Histogram()
        self.hist.setMaximumWidth(225)
        self.hist.setFixedHeight(69)
        self.name=Elide("空间渲染","strong")
        self.desc=Elide("本机预览","muted")
        self.score=Elide("","sub")
        stats=QVBoxLayout()
        stats.setSpacing(4)
        stats.addWidget(self.name)
        stats.addWidget(self.desc)
        stats.addWidget(self.score)
        l.addLayout(row((self.hist,3),7,rule(True),7,(stats,4)))
        self.left.addWidget(foot)
        self.controls=QWidget()
        controls=layout(self.controls,V,(0,0,2,2),11)
        self.sc=scroll(self.controls,301)
        self.sc.setMaximumWidth(344)
        self.sc.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Expanding)
        self.content.addWidget(self.sc)
        self.recipe=Combo(["我的方案"])
        self.recipe.activated.connect(self.use_recipe)
        line=row((self.recipe,1),btn("",self.save_recipe,"save","plain","保存当前调色方案"),
                 btn("",self.clear,"reset","plain","恢复所有参数到原片"))
        controls.addLayout(line)
        self.refresh_recipes()
        film,f=box(14,10)
        f.addLayout(row(label("胶片模拟","h"),None,btn("胶片库  ›",lambda:self.main.switch("lut"),kind="plain")))
        self.lut=Combo()
        self.refresh_luts()
        self.lut.activated.connect(self.schedule)
        f.addWidget(self.lut)
        self.strength=Range("滤镜强度",50,150,100,"%",25)
        self.haze=Range("去除薄雾",-100,100,0,"",20,True)
        f.addWidget(self.strength)
        f.addWidget(self.haze)
        controls.addWidget(film)
        optic,o=box(14,9)
        o.addLayout(row(label("光学渲染","h"),None,label("拍摄后","sub")))
        self.red=Segments(lab.LEVELS,3)
        self.glow=Segments(lab.LEVELS,2)
        o.addWidget(label("高光红晕  ·  Halation","muted"))
        o.addWidget(self.red)
        o.addWidget(label("高光辉光  ·  Bloom","muted"))
        o.addWidget(self.glow)
        controls.addWidget(optic)
        stamp,s=box(14,9)
        s.addLayout(row(label("胶片日期戳","h"),None,label("入画","muted")))
        self.style=Combo(lab.STYLES)
        self.style.activated.connect(self.schedule)
        s.addWidget(self.style)
        self.source=Segments(("拍摄日期","指定日期"))
        self.source.changed.connect(self.schedule)
        self.manual=QDateEdit(QDate.currentDate())
        self.manual.setDateRange(QDate(2000,1,1),QDate(2099,12,31))
        self.manual.setDisplayFormat("yyyy-MM-dd")
        self.manual.setCalendarPopup(True)
        self.manual.dateChanged.connect(self.schedule)
        self.date_hint=label("","muted",True)
        self.opacity=Range("不透明度",1,100,85,"%")
        s.addWidget(self.source)
        s.addWidget(self.manual)
        s.addWidget(self.date_hint)
        s.addWidget(self.opacity)
        controls.addWidget(stamp)
        controls.addWidget(label("机内渲染请用静态单张、JPEG 或 RAW+JPEG，清晰度设为 −1。","sub",True))
        controls.addStretch(1)
        self.timer=QTimer(self)
        self.timer.setInterval(95)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.draw)
        for control in (self.red,self.glow,self.strength,self.haze,self.opacity):
            control.changed.connect(self.schedule)
        self.block=False
        self.load_scene()

    def refresh_luts(self):
        old=self.lut.currentData()
        old_slot=next((name for name in store.SLOTS if old and Path(old).name==name and
                       Path(old).parent in (self.lib.drafts/"LUTS",lab.bank_info()[0]/"card"/"LUTS")),None)
        if old_slot:old=str(self.lib.file(store.exact_key(old_slot)))
        self.lut.clear()
        self.lut.addItem("原色   /   不套用 LUT","")
        titles=self.lib.captions()
        for slot,title in lab.bank_info()[1]:
            p=self.lib.file(store.exact_key(slot))
            self.lut.addItem((title if slot not in titles else title+"  ·  "+titles[slot]),str(p))
        if old:
            self.pick_lut(old)
    def refresh_recipes(self):
        self.recipe.clear()
        self.recipe.addItem("我的调色方案",None)
        for p in sorted(self.lib.recipes.glob("*.json"),key=lambda f:f.stat().st_mtime,reverse=True):
            self.recipe.addItem(p.stem,str(p))

    def activate(self):
        if self.pic is not None and self.lut.currentData() and not Path(self.lut.currentData()).is_file():
            self.refresh_luts()
    def pick_lut(self,path,name=None):
        k=self.lut.findData(str(path))
        if k<0:
            self.lut.addItem(name or Path(path).stem,str(path))
            k=self.lut.count()-1
        self.lut.setCurrentIndex(k)
    def fill_recipe(self,r):
        self.block=True
        try:
            self.pick_lut(r.lut)
            self.strength.set(r.strength)
            self.haze.set(r.haze)
            self.red.set(r.red)
            self.glow.set(r.glow)
            self.style.setCurrentIndex(r.style)
            self.opacity.set(r.opacity)
            self.source.set(int(bool(r.manual)))
            if r.manual:self.manual.setDate(QDate.fromString(r.manual,"yyyy-MM-dd"))
        finally:
            self.block=False
        self.schedule()
    def clear(self):
        self.recipe.setCurrentIndex(0)
        self.fill_recipe(lab.Recipe())
    def value(self):
        return lab.Recipe(lut=self.lut.currentData() or "",strength=self.strength.value(),
            haze=self.haze.value(),red=self.red.index(),glow=self.glow.index(),style=self.style.currentIndex(),
            opacity=self.opacity.value(),manual=self.manual.date().toString("yyyy-MM-dd") if self.source.index() else "")

    def save_recipe(self):
        r=self.value()
        name,okay=QInputDialog.getText(self,"保留调色方案","方案名称")
        if okay:
            try:
                p=self.lib.remember(name,r)
                self.refresh_recipes()
                self.recipe.setCurrentIndex(self.recipe.findData(str(p)))
                self.say("已保存调色方案  ·  "+name)
            except Exception as err:self.fail(err)

    def use_recipe(self,index):
        if index:
            try:
                name,r=self.lib.recall(self.recipe.currentData())
                self.fill_recipe(r)
                self.say("已应用  ·  "+name)
            except Exception as err:self.fail(err)
    def select(self):
        p=QFileDialog.getOpenFileName(self,"选择照片","",PIC_FILTER)[0]
        if p:self.load(p)
    def load_scene(self):
        self._open(None,lambda:(target.night(),date.today().isoformat(),{}))

    def load(self,path):
        p=Path(path)
        self._open(p,lambda:lab.open_photo(p,1536))

    def _open(self,path,reader):
        self.stage+=1
        token=self.stage
        self.save.setEnabled(False)
        def done(result):
            if self.stage!=token:return
            self.pic,self.day,fields=result
            self.path=path
            self.rendered=None
            self.viewer.show_pair(self.pic,None,True)
            self.filename.setText(path.name if path else "光源测试图   /   合成场景")
            self.detail.setText(f"{self.pic.width} × {self.pic.height}   预览")
            self.schedule()
            if not path:self.say("拖入照片开始调色，按住画面查看原片，滚轮放大。")
            else:self.say("载入完成。导出时将从原始文件重新处理全尺寸图像。")
        def fail(err):
            if self.stage!=token:return
            self.fail(err)
            self.save.setEnabled(self.rendered is not None)
        self.run("正在载入照片",reader,done,fail=fail)

    def schedule(self,*_):
        if self.block:return
        r=self.value()
        self.strength.setEnabled(bool(r.lut))
        self.source.setVisible(bool(r.style))
        self.opacity.setVisible(bool(r.style))
        self.manual.setVisible(bool(r.style and r.manual))
        self.date_hint.setVisible(bool(r.style and not r.manual))
        self.date_hint.setText(("EXIF   "+self.day if self.path else "测试图使用本机日期  "+self.day)
            if self.day else "原片缺少拍摄日期，请切到指定日期。")
        self.generation+=1
        self.save.setEnabled(False)
        self.timer.start()
    def draw(self):
        if self.busy or self.pic is None:return
        r=self.value()
        source,day,token=self.pic,self.day,self.generation
        stage=self.stage
        self.busy=True
        def valid():
            self.busy=False
            if token!=self.generation or self.stage!=stage:
                if token!=self.generation:self.timer.start(5)
                return False
            return True
        def ready(result):
            if not valid():return
            img,det=result
            self.viewer.show_pair(source,img)
            self.rendered=img
            self.hist.show_hist(img)
            self.last_recipe=r
            self.name.setText(self.lut.currentText()+("  ·  "+str(r.strength)+"%" if r.lut else ""))
            self.desc.setText(f"红晕   {lab.LEVELS[r.red]}     辉光   {lab.LEVELS[r.glow]}     去雾   {r.haze:+}")
            self.score.setText(("日期   "+det["date"]+"    " if det["date"] else "RGB   /   sRGB      ")+
                (("光晕已入画" if det["changed"] else "高光受保护" if det["light"] else "未检测到强光") if r.red or r.glow else "已关闭光学渲染"))
            self.note.setText("按住看原片   ·   滚轮缩放   ·   双击复位")
            self.save.setEnabled(True)
        def failed(err):
            if not valid():return
            self.viewer.show_pair(source)
            self.rendered=None
            self.last_recipe=None
            self.hist.show_hist(source)
            self.name.setText("当前显示原片")
            self.desc.setText(str(err))
            self.note.setText(str(err))
            self.score.setText("")
            self.say(str(err))
        self.run("处理中  ·  光学渲染",lambda:lab.develop(source,r,day),ready,fail=failed)

    def export(self):
        if self.rendered is None or self.last_recipe is None:return
        p=self.path
        prefix=p.stem if p else "GFX-test"
        dest=QFileDialog.getSaveFileName(self,"导出全尺寸副本",prefix+"-GFX.jpg","JPEG (*.jpg *.jpeg)")[0]
        if not dest:return
        recipe=self.last_recipe
        sample=self.pic
        day=self.day
        def worker():
            store.safe_local(Path(dest).parent)
            if p:return lab.export_jpeg(p,dest,recipe)
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                base=Path(td)/"Scene.png"
                sample.save(base)
                return lab.export_jpeg(base,dest,replace(recipe,manual=recipe.manual or day))
        def done(result):
            self.say("全尺寸 JPEG 已保存到  "+result[0])
        self.run("正在导出全尺寸 JPEG",worker,done,key="full-size",long=True)

    def request_stop(self):
        self.stop.set()
        self.cancel.setEnabled(False)

    def batch(self):
        paths=QFileDialog.getOpenFileNames(self,"选择要批量导出的照片","",PIC_FILTER)[0]
        if paths:self.batch_paths(paths)
    def batch_paths(self,paths):
        if self.main.busy("full-size"):
            self.say("请等待上一次导出完成。")
            return
        dest=open_folder(self,"选择批量输出位置，将新建文件夹")
        if not dest:return
        recipe=self.value()
        self.stop.clear()
        self.cancel.show()
        self.cancel.setEnabled(True)
        def run(progress):
            return batch_export(paths,dest,recipe,self.stop,progress)
        def complete(result):
            self.cancel.hide()
            folder,n,errors,skipped=result
            self.say(f"导出 {n} 张  ·  失败 {errors} 张  ·  未处理 {skipped} 张    {folder}")
            if errors and not self.main.testing:
                QMessageBox.information(self,"批量导出",self.main.notice+"\n请查看输出目录中的「导出记录.txt」。")
        def fail(error):
            self.cancel.hide()
            self.fail(error)
        self.run("正在准备批量导出",run,complete,fail=fail,key="full-size",long=True,progress=True)


def batch_export(paths,destination,recipe,stop,progress):
    folder=store.mkdir(store.safe_local(destination)/("GFX-"+store.now()))
    n=errors=0
    report=[]
    if recipe.lut:
        # Pin the table for this job, even when another tab changes the library.
        film=store.save_bytes(folder/"所用色表.cube",store.encode_cube(lab.table(lab.Recipe(lut=recipe.lut))))
        recipe=replace(recipe,lut=str(film))
    store.save_bytes(folder/"调色参数.json",store.json_data(store.asdict(recipe)))
    for i,src in enumerate(paths,1):
        if stop.is_set():break
        p=Path(src)
        progress(f"导出  {i} / {len(paths)}    {p.name}")
        try:
            dest=store.unique_name(folder,p.stem+"-GFX",".jpg")
            lab.export_jpeg(p,dest,recipe)
            n+=1
            report.append(f"完成   {p.name}   →   {dest.name}")
        except Exception as error:
            errors+=1
            report.append(f"失败   {p.name}   {error}")
    left=len(paths)-n-errors
    report.insert(0,f"导出 {n} 张  ·  失败 {errors} 张  ·  未处理 {left} 张")
    store.save_bytes(folder/"导出记录.txt",("\n".join(report)+"\n").encode("utf-8-sig"))
    return folder,n,errors,left
