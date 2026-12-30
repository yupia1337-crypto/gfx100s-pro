"""Full 49-entry colour bank, with import, draft assignment and comparison."""
from __future__ import annotations
from pathlib import Path
from PIL import Image,ImageOps
import json
import io

from ui import *
from viewer import Photo,ZoomBar
import lab,store,target


def make_icons(paths,source):
    small=ImageOps.fit(source,(84,56),Image.Resampling.LANCZOS)
    thumbs=[]
    for path in paths:
        try:thumbs.append(lab.film(small,lab.Recipe(lut=str(path))))
        except (OSError,ValueError):thumbs.append(None)
    return thumbs


class Films(Page):
    def __init__(self,main):
        super().__init__(main,"胶片库","49 个机内位置")
        self.actions.addWidget(btn("导入预设",self.select,"import"))
        self.actions.addWidget(btn("导出色表",self.export,"export"))
        self.actions.addWidget(btn("带入暗房",self.to_lab,"lab","primary"))
        self.token=0
        self.thumbs=0
        self.rows=[]
        self.source=None
        self.files=[]
        self.path=None
        self.current_img=None
        self.current_title=""
        self.origin=0
        self.recent={}
        self.external=None
        self.active_name=None
        self._ready=False
        self.favfile=self.lib.state/"favorites.json"
        self.fav=set()
        if self.favfile.exists():
            try:self.fav={str(k) for k in json.loads(store.clean(self.favfile).read_text("utf8"))}
            except (OSError,ValueError,TypeError):pass
        l=QVBoxLayout()
        l.setSpacing(9)
        self.filters=Segments(["全部","个人","收藏","已导入"])
        self.filters.changed.connect(self.filter)
        self.find=QLineEdit()
        self.find.setPlaceholderText("搜索名称或槽位")
        self.find.textChanged.connect(self.filter)
        self.bank=table(["  效果","名称","来源"],[88,0,62])
        self.bank.verticalHeader().setDefaultSectionSize(56)
        self.bank.setIconSize(QSize(69,46))
        self.bank.itemSelectionChanged.connect(self.select_row)
        self.count=label("","muted")
        l.addWidget(self.find)
        l.addWidget(self.filters)
        l.addWidget(self.bank,1)
        l.addWidget(self.count)
        column=QWidget()
        column.setLayout(l)
        l.setContentsMargins(0,0,0,0)
        column.setMinimumWidth(316)
        column.setMaximumWidth(440)
        self.content.addWidget(column,4)
        right=QVBoxLayout()
        right.setSpacing(10)
        self.content.addLayout(right,7)
        self.title=Elide("","h")
        self.star=btn("",self.favorite,"star","plain","收藏或取消收藏")
        self.star.setCheckable(True)
        self.view=Photo("选择色表，在此对照当前暗房照片。")
        self.view.mode(2)
        right.addLayout(row(self.star,(self.title,1),ZoomBar(self.view)))
        right.addWidget(self.view,1)
        self.info=Elide("","muted")
        self.more=btn("查看说明",self.show_info,"info","plain")
        right.addLayout(row((self.info,1),self.more))
        choices,c=box(14,8)
        c.addWidget(label("分配机内位置","h"))
        self.dest=Combo()
        for key,name in lab.bank_info()[1]:self.dest.addItem(name+"  /  "+key,key)
        self.dest.setCurrentIndex(5)
        self.space=Combo(("sRGB","Rec.709 Gamma 2.4","线性 sRGB"))
        c.addLayout(row((self.dest,1),btn("存入草稿",self.stage,"save"),btn("恢复内置",self.original)))
        c.addWidget(label("分配会改变该位置的颜色，机内名称保留。原始色表可随时恢复。","sub",True))
        right.addWidget(choices)
        self.source_name=Elide("","muted")
        self.space.setMaximumWidth(166)
        right.addLayout(row((self.source_name,1),label("导入空间","sub"),self.space))
        self._ready=True

    def activate(self):
        page=self.main.get("lab")
        self.source=page.pic or target.night()
        self.source_name.setText("对照照片  ·  "+(page.path.name if page.path else "内置光源测试图"))
        self.update_list()

    def update_list(self,active=None):
        old=active or self.active_name or "LOOK03.CUB"
        captions=self.lib.captions()
        self.rows=[]
        for file,title in lab.bank_info()[1]:
            path=self.lib.file(store.exact_key(file))
            personal=file in store.PERSONAL
            desc=title if file not in captions else title+"  /  "+captions[file]
            self.rows.append((file,desc,path,"草稿" if path.parent.parent==self.lib.drafts else
                              "个人" if personal else "内置",personal))
        for f in sorted(self.lib.films.glob("*.cub"),key=lambda z:z.stat().st_mtime,reverse=True):
            self.rows.append(("本机/"+f.name,f.stem,f,"导入",False))
        data=[]
        for file,title,path,cat,personal in self.rows:
            name=QTableWidgetItem(("★  " if file in self.fav else "")+title)
            name.setToolTip(title+"\n"+file)
            if file in self.fav:name.setForeground(QColor("#ffb683"))
            data.append([QTableWidgetItem(""),name,cat])
        fill(self.bank,data)
        self.filter()
        for i,r in enumerate(self.rows):
            if r[0]==old and not self.bank.isRowHidden(i):
                self.bank.selectRow(i)
                self.bank.scrollToItem(self.bank.item(i,0))
                break
        self.thumbs+=1
        generation=self.thumbs
        source=self.source
        all_paths=[r[2] for r in self.rows]
        def have(images):
            if generation!=self.thumbs:return
            for i,im in enumerate(images):
                if im is not None:self.bank.item(i,0).setIcon(QIcon(pix(im)))
        self.run("生成胶片缩略图",lambda:make_icons(all_paths,source),have)

    def filter(self,*_):
        if not self._ready:return
        q=self.find.text().casefold().strip()
        k=self.filters.index()
        visible=[]
        for i,(key,name,path,kind,personal) in enumerate(self.rows):
            shown=(q in (name+" "+key).casefold()) and (k==0 or k==1 and personal
                     or k==2 and key in self.fav or k==3 and kind=="导入")
            self.bank.setRowHidden(i,not shown)
            if shown: visible.append(i)
        self.count.setText(f"显示 {len(visible)} 款    ·    已收藏 {len(self.fav)} 款")
        if not chosen(self.bank):
            if visible:self.bank.selectRow(visible[0])
            else:
                self.bank.clearSelection()
                self.select_row()
                self.count.setText(("尚未导入，点上方「导入预设」。" if k==3 else "还没有收藏，点名称左侧星形。" if k==2 else "没有符合条件的胶片。"))

    def select_row(self):
        self.token+=1
        token=self.token
        rows=chosen(self.bank)
        self.star.setEnabled(bool(rows))
        self.star.setChecked(False)
        self.path=None
        self.current_title=""
        self.info.setText("")
        self.view.show_pair(None)
        self.title.setText("请选择胶片")
        if not rows:return
        file,name,path,cat,personal=self.rows[rows[0]]
        self.active_name=file
        self.star.setChecked(file in self.fav)
        self.star.setIcon(icon("star",ACCENT if file in self.fav else INK))
        self.title.setText(name)
        text=self.recent.get(file)
        if text is None and cat=="导入":
            info=path.with_suffix(".txt")
            if info.is_file():text=store.clean(info).read_text("utf8")[:3000]
        self.current_title=name
        self.info.setText(text or (file+"   ·   16 阶   ·   "+cat+"    /    "+
            ("按全局调色近似 XMP" if personal else "仅比较色表，关闭光晕与日期")))
        self.more.setEnabled(bool(text))
        self.more.setVisible(bool(text))
        if file in store.SLOTS:self.dest.setCurrentIndex(self.dest.findData(file))
        current=self.source
        def ready(result):
            if token!=self.token:return
            self.path=path
            self.view.show_pair(current,result,True)
        def error(err):
            if token==self.token:self.info.setText(str(err))
        self.run("载入胶片",lambda:lab.film(current,lab.Recipe(lut=str(path))),ready,fail=error)

    def show_info(self):
        dlg=QMessageBox(self)
        dlg.setTextFormat(Qt.TextFormat.PlainText)
        dlg.setWindowTitle("导入说明")
        dlg.setText(self.info.full[:1400])
        dlg.addButton("关闭",QMessageBox.ButtonRole.AcceptRole)
        dlg.exec()

    def favorite(self):
        if self.active_name is None:return
        self.fav.symmetric_difference_update({self.active_name})
        store.save_bytes(self.favfile,store.json_data(sorted(self.fav)),replace=True)
        self.update_list()

    def select(self):
        paths=QFileDialog.getOpenFileNames(self,"导入胶片","",
                 "胶片预设 (*.xmp *.cube *.cub)")[0]
        if paths:self.import_files(paths)

    def import_files(self,paths):
        space=self.space.currentText()
        def worker(progress):
            saved=[]
            warnings=[]
            for i,p in enumerate(paths,1):
                try:
                    progress(f"转换 {i} / {len(paths)}    {Path(p).name}")
                    data,text,partial=store.convert(p,space)
                    path=store.unique_name(self.lib.films,Path(p).stem,".cub")
                    suffix=("仅转换支持的全局颜色。局部蒙版和空间效果请另行处理。\n" if partial else "")
                    store.save_bytes(path,data)
                    store.save_bytes(path.with_suffix(".txt"),(suffix+text).encode("utf8"))
                    saved.append("本机/"+path.name)
                except Exception as err:warnings.append(Path(p).name+"  "+str(err))
            return saved,warnings
        def complete(result):
            saved,warnings=result
            if saved:
                self.filters.set(3)
                self.find.clear()
                self.update_list(saved[0])
                self.say(f"已导入 {len(saved)} 款本机色表，选择一款分配机内位置。")
            if warnings:self.fail("有以下文件未完整导入。\n"+"\n".join(warnings[:8]))
        self.run("转换胶片预设",worker,complete,key="lut-import",progress=True)

    def stage(self):
        if not self.path:return
        key=self.dest.currentData()
        source=self.path
        title=self.current_title
        if source==self.lib.file(store.exact_key(key)):
            self.say("此色表已在该位置。")
            return
        if not confirm(self,"写入本机草稿",f"将 {title} 分配给 {self.dest.currentText()}。\n卡上对应位置保持原状。","保存草稿"):return
        self.lib.set_film(key,store.clean(source).read_bytes(),title)
        self.changed(key)
    def original(self):
        key=self.dest.currentData()
        if not confirm(self,"恢复内置色表",f"恢复 {self.dest.currentText()} 的出厂草稿。当前内容会在本机留存。","恢复"):return
        self.lib.set_film(key,store.source_for(store.exact_key(key)).read_bytes(),"")
        self.changed(key)
    def changed(self,key):
        self.filters.set(0)
        self.find.clear()
        self.update_list(key)
        page=self.main.get("lab")
        page.refresh_luts()
        page.schedule()
        self.say("已更新本机胶片位置  "+key+"。可在「版本与备份」同步。")
    def to_lab(self):
        if not self.path:
            self.say("请先选中可用的色表。")
            return
        labpage=self.main.switch("lab")
        labpage.fill_recipe(lab.Recipe(lut=str(self.path)))
        self.say("已将该胶片应用于暗房原片。")
    def export(self):
        if not self.path:return
        p=QFileDialog.getSaveFileName(self,"导出相机色表",self.path.stem+".cube","3D LUT (*.cube)")[0]
        if not p:return
        store.safe_local(Path(p).parent)
        store.save_bytes(p,store.validate("LUTS/USER.CUB",store.clean(self.path).read_bytes()))
        self.say("色表已保存至 "+p)
