"""Local photo browser and paired image analysis."""
from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from ui import *
from viewer import Photo,ZoomBar
import lab,store,observe


class Gallery(Page):
    def __init__(self,main):
        super().__init__(main,"照片管理","本机 / 存储卡")
        self.actions.addWidget(btn("光效测试图",self.lights,"sun","plain","全屏显示 12 个测试亮点。按 Esc 或单击返回。"))
        self.actions.addWidget(btn("打开目录",self.select_dir,"folder"))
        self.actions.addWidget(btn("复制所选",self.copy_files,"import"))
        self.send=btn("送入暗房",self.to_lab,"lab","primary")
        self.actions.addWidget(self.send)
        self.dir=None
        self.media=[]
        self.data={}
        self.token=0
        self.ref=None
        self.ref_im=None
        self.current=None
        self.current_im=None
        self.file=None
        self.find=QLineEdit()
        self.find.setPlaceholderText("按文件名筛选")
        self.find.textChanged.connect(self.filter)
        self.types=Combo(("全部类型","JPEG / 其他照片","RAW","视频"))
        self.types.currentIndexChanged.connect(self.filter)
        self.choose=table(["文件","大小","修改时间"],[0,80,131],True)
        self.choose.itemSelectionChanged.connect(self.request)
        self.choose.itemDoubleClicked.connect(self.open_photo)
        self.directory=Elide("选择 DCIM 或照片文件夹。")
        self.tally=label("0 张","muted")
        self.queue=QTimer(self)
        self.queue.setSingleShot(True)
        self.queue.timeout.connect(self.preview)
        left,l=box(0,9,"")
        left.setMinimumWidth(332)
        l.addLayout(row((self.find,5),(self.types,4),btn("",self.reload,"reset","plain","刷新目录")))
        l.addWidget(self.choose,1)
        l.addLayout(row((self.directory,1),self.tally))
        self.content.addWidget(left,4)
        right=QVBoxLayout()
        right.setSpacing(9)
        self.content.addLayout(right,6)
        self.title=Elide("照片预览","h")
        self.viewer=Photo("选择左栏照片浏览，或直接把照片拖进这里。",True)
        self.viewer.dropped.connect(self.dropped)
        self.left_before=btn("设为基准",self.reference,"split","plain")
        self.do_compare=btn("对比",self.compare,"swap","plain")
        self.clear_btn=btn("",self.clear,"reset","plain","取消基准")
        right.addLayout(row((self.title,1),self.left_before,self.do_compare,self.clear_btn))
        right.addWidget(self.viewer,1)
        self.reference_name=Elide("选择一张基准片，再选择效果片。")
        right.addLayout(row((self.reference_name,1),ZoomBar(self.viewer)))
        self.lens=Elide("EXIF 拍摄信息","strong")
        self.details=Elide("光圈、快门、ISO 和拍摄时间")
        self.export_button=btn("导出报告",self.report,"export","plain")
        self.result=label("光晕测量建议使用固定机位，保持曝光、焦点和白平衡相同。","muted",True)
        self.metrics=[label("—","strong") for i in range(4)]
        stats,s=box(14,6)
        s.addLayout(row((self.lens,1),self.export_button))
        s.addWidget(self.details)
        s.addSpacing(3)
        s.addWidget(rule())
        line=QHBoxLayout()
        for key,metric in zip(("平均 ΔE76","亮度变化","红晕变化","辉光变化"),self.metrics):
            g=QVBoxLayout()
            g.setSpacing(4)
            g.addWidget(label(key,"sub"))
            g.addWidget(metric)
            line.addLayout(g,1)
        s.addLayout(line)
        s.addWidget(self.result)
        right.addWidget(stats)
        self.state()

    def lights(self):
        from optic_target import Target
        self.chart=Target(self)
        self.chart.showFullScreen()

    def state(self):
        self.left_before.setEnabled(self.current_im is not None)
        self.do_compare.setEnabled(bool(self.current_im is not None and self.ref and self.ref!=self.file))
        self.clear_btn.setEnabled(bool(self.ref))
        self.export_button.setEnabled(bool(self.data.get("photo") or self.data.get("comparison")))
        self.send.setEnabled(self.current_im is not None)
    def select_dir(self):
        path=open_folder(self,"选择照片文件夹或卡")
        if path:self.load(path)
    def dropped(self,p):
        item=Path(p)
        if item.is_dir():self.load(item)
        elif item.is_file():self.load(item.parent,item.name)
    def reload(self):
        if self.dir:self.load(self.dir)
        else:self.select_dir()
    def load(self,path,focus=None):
        directory=Path(path).absolute()
        def scan():
            info=observe.card_info(directory)
            items=observe.index_media(directory,5000)
            return info,items
        def loaded(result):
            self.token+=1
            self.dir=directory
            self.main.media_root=directory
            self.queue.stop()
            fill(self.choose,[])
            self.file=self.current=self.current_im=None
            card,self.media=result
            self.data={"root":str(directory),"card":card,"media":self.media,"warnings":[]}
            self.clear()
            self.find.clear()
            self.types.setCurrentIndex(0)
            self.directory.setText(str(directory))
            fill(self.choose,[(r["name"],size_str(r["size"]),r["modified"][2:16]) for r in self.media])
            self.filter()
            index=next((i for i,r in enumerate(self.media) if r["name"]==focus),0)
            if self.media:
                self.choose.selectRow(index)
                self.choose.scrollToItem(self.choose.item(index,0))
                self.say("已读取 "+str(len(self.media))+" 个文件。"+("达到上限，可缩小到子目录。" if len(self.media)==5000 else ""))
            else:
                self.request()
                self.say("当前目录没有支持的影像。")
        self.run("读取照片目录",scan,loaded,key="media-index")

    def filter(self,*_):
        key=self.find.text().strip().casefold()
        kind=self.types.currentIndex()
        count=0
        for i,r in enumerate(self.media):
            is_movie=r["kind"] in ("MOV","MP4","AVI")
            raw=r["kind"]=="RAF"
            match=not kind or kind==1 and not (raw or is_movie) or kind==2 and raw or kind==3 and is_movie
            if key not in r["name"].casefold():match=False
            self.choose.setRowHidden(i,not match)
            if match:count+=1
        self.tally.setText(f"{count} 项")
        if not chosen(self.choose):
            self.choose.clearSelection()
            self.request()

    def request(self):
        self.token+=1
        self.queue.stop()
        self.file=None
        self.current=None
        self.current_im=None
        self.data.pop("photo",None)
        self.data.pop("comparison",None)
        self.title.setText("照片预览")
        self.lens.setText("EXIF 拍摄信息")
        self.details.setText("")
        self.viewer.mode(1)
        self.viewer.show_pair(None)
        self.reset_results()
        self.state()
        if chosen(self.choose):self.queue.start(110)

    def reset_results(self):
        for q in self.metrics:q.setText("—")
        self.result.setText("请先设定基准，再选择同场景另一张照片进行对比。")

    def preview(self):
        rows=chosen(self.choose)
        if not rows:return
        row=self.choose.currentRow()
        if row not in rows:row=rows[0]
        file=Path(self.media[row]["path"])
        self.file=file
        self.current=self.media[row]
        self.title.setText(file.name)
        self.tally.setText(f"选中 {len(rows)} 项")
        if file.suffix.lower() not in lab.PHOTO_EXT:
            self.details.setText(self.current["modified"]+"    "+size_str(self.current["size"]))
            self.lens.setText("视频  /  "+file.suffix.upper().lstrip("."))
            self.viewer.hint="视频可复制。双击文件名可打开本机播放器。"
            self.viewer.update()
            return
        self.viewer.hint="正在读取照片…"
        self.viewer.update()
        token=self.token
        def worker():
            return lab.open_photo(file,1280)[0],observe.photo_info(file)
        def complete(result):
            if token!=self.token:return
            image,meta=result
            self.current_im=image
            self.data["photo"]=meta
            self.viewer.show_pair(image,None,True)
            self.lens.setText("   /   ".join(str(x) for x in (meta["model"],meta["lens"],
                f"{meta['width']} × {meta['height']}") if x))
            self.details.setText("      ".join(str(x) for x in (meta["datetime"],meta["focal"],meta["aperture"],
                meta["shutter"],"ISO "+str(meta["iso"]) if meta["iso"] else "") if x) or "未读取到拍摄参数。")
            self.result.setText("选择「对比」测量两片差异。" if self.ref and self.ref!=file else "选定基准后再选择一张照片。")
            self.state()
        def failed(err):
            if token!=self.token:return
            self.viewer.hint="预览失败"
            self.viewer.update()
            self.result.setText(str(err)[:110])
            self.say(str(err))
        self.run("读取 "+file.name,worker,complete,fail=failed)
    def reference(self):
        if self.current_im is None:return
        self.ref,self.ref_im=self.file,self.current_im
        self.reference_name.setText("基准   "+self.file.name)
        self.viewer.mode(1)
        self.viewer.show_pair(self.current_im,None,True)
        self.data.pop("comparison",None)
        self.reset_results()
        self.state()
        self.say("基准片已固定，请选择同一场景的另一张照片。")
    def clear(self):
        self.token+=1
        self.ref=self.ref_im=None
        self.data.pop("comparison",None)
        self.viewer.show_pair(self.current_im,None,True)
        self.viewer.mode(1)
        self.reference_name.setText("选择一张基准片，再选择效果片。")
        self.reset_results()
        self.state()
    def compare(self):
        if not self.ref or self.current_im is None:return
        a,b=self.ref,self.file
        self.token+=1
        token=self.token
        def complete(result):
            if token!=self.token:return
            self.data["comparison"]=result
            same=abs(self.ref_im.width/self.ref_im.height-self.current_im.width/self.current_im.height)<.025
            if same:
                self.viewer.names=("基准","对照")
                self.viewer.show_pair(self.ref_im,self.current_im,True)
                self.viewer.mode(2)
            for field,metric in zip(("delta_e","brightness_delta","red_halo","glow"),self.metrics):
                v=result.get(field)
                metric.setText("—" if v is None else (f"{v:.2f}" if field=="delta_e" else f"{v:+.2f}"))
            self.result.setText((result["summary"]+"  ·  "+("，".join(result["reasons"]) if not result["comparable"]
               else "未找到可用孤立亮点" if not result["regions"] else result["optical_hint"]))[:130])
            self.result.setToolTip("\n".join(result["warnings"]))
            self.say("对照完成，完整信息可导出为报告。")
        self.run("比对构图、颜色和高光分布",lambda:observe.compare(a,b),complete,key="compare")
    def to_lab(self):
        if self.file and self.current_im is not None:self.main.switch("lab").load(self.file)
    def open_photo(self,*_):
        if not self.file:return
        if self.file.suffix.lower() in lab.PHOTO_EXT:self.to_lab()
        elif self.file.suffix.lower() in (".mov",".mp4",".avi"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(store.clean(self.file))))
    def copy_files(self):
        files=[self.media[i]["path"] for i in chosen(self.choose)]
        if not files:
            self.say("请先选择照片。按住 Ctrl 可多选。")
            return
        dest=open_folder(self,"复制到本机目录")
        if not dest:return
        def done(r):
            self.say(f"已复制 {len(r['copied'])} 个，跳过 {len(r['skipped'])} 个。  "+dest)
            if r["warnings"]:self.fail("\n".join(r["warnings"][:6]))
        self.run("复制影像到本机",lambda:observe.import_media(files,store.safe_local(dest)),done,long=True,key="card")
    def report(self):
        export_report(self,dict(self.data),"GFX-照片对比")


def export_report(page,data,title):
    dest=QFileDialog.getSaveFileName(page,"保存本机报告",title+".html","离线网页 (*.html);;文本 (*.txt);;Markdown (*.md)")[0]
    if not dest:return
    store.safe_local(Path(dest).parent)
    page.run("导出诊断报告",lambda:observe.export_report(dest,data),lambda path:page.say("报告已保存  ·  "+str(path)))
