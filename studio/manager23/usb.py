"""USB read-only workflows with a one-frame mailbox and explicit start/stop."""
from __future__ import annotations
from pathlib import Path
from threading import Event, Lock
from datetime import datetime
import io
import time
import numpy as np
from ui import *
from viewer import Photo,ZoomBar
import connect,store


class Camera(Page):
    status=Signal(int,object)
    def __init__(self,main):
        super().__init__(main,"USB 联机","GFX100S")
        self.scan_button=btn("检测连接",self.detect,"reset")
        self.open_button=btn("读取相机目录",self.listing,"folder","primary")
        self.actions.addWidget(self.scan_button)
        self.actions.addWidget(self.open_button)
        self.engine=connect.LiveView()
        self.guard=Lock()
        self.newest=None
        self.captured=None
        self.ref=None
        self.mode=""
        self.token=0
        self.session=0
        self.stopping=Event()
        self.data=[]
        self.last_dest=None
        self.status.connect(self.state,Qt.ConnectionType.QueuedConnection)
        self.tick=QTimer(self)
        self.tick.setInterval(54)
        self.tick.timeout.connect(self.flush)
        self.detail=label("检测设备后可查看 USB、相机目录和 X Webcam 的独立状态。","muted",True)
        body=QWidget()
        cols=layout(body,gap=12)
        self.content.addWidget(body)
        group=QHBoxLayout()
        group.setSpacing(10)
        self.sources=[]
        for name,ic in (("USB 设备","usb"),("相机目录","media"),("取景源","eye")):
            card,line=box((14,12,14,12),6)
            pic=label()
            pic.setPixmap(icon(ic,DUST).pixmap(18,18))
            status=Elide("尚未检测","strong")
            self.sources.append(status)
            line.addLayout(row(pic,label(name,"muted"),None))
            line.addWidget(status)
            group.addWidget(card,1)
        cols.addLayout(group)
        self.tabs=Segments(["读取与导入","实时取景"])
        self.tabs.setFixedWidth(230)
        self.pages=QStackedWidget()
        self.tabs.changed.connect(self.select_page)
        cols.addLayout(row(self.tabs,6,(self.detail,1)))
        self.pages.addWidget(self._reader())
        self.pages.addWidget(self._live())
        cols.addWidget(self.pages,1)
        self.message=Elide("相机未连接时也可在「照片管理」打开本地文件，或在「拍摄日志」读取测试卡。")
        self.abort=btn("停止传输",self.request_stop,"stop")
        self.abort.hide()
        self.to_folder=btn("查看已导入照片  ›",self.to_gallery,kind="plain")
        self.to_folder.hide()
        cols.addLayout(row((self.message,1),self.abort,self.to_folder))

    def _reader(self):
        body=QWidget()
        line=layout(body,H,gap=14)
        left=QVBoxLayout()
        left.setSpacing(9)
        self.slots=Combo(["全部卡槽","槽 1","槽 2"])
        self.slots.currentIndexChanged.connect(self.filter)
        self.seek=QLineEdit()
        self.seek.setPlaceholderText("搜索文件或文件夹")
        self.seek.textChanged.connect(self.filter)
        self.pick=btn("全选",self.all_visible,kind="plain")
        left.addLayout(row((self.slots,2),(self.seek,5),self.pick))
        self.items=table(["槽位","文件","格式","大小","日期"],[56,0,72,85,151],True)
        self.items.itemSelectionChanged.connect(self.changed)
        left.addWidget(self.items,1)
        self.stats=Elide("相机目录尚未读取。")
        self.copy=btn("导入所选",self.receive,"import","primary")
        left.addLayout(row((self.stats,1),self.copy))
        self.copy.setEnabled(False)
        line.addLayout(left,1)
        card,g=box(16,10)
        card.setMinimumWidth(239)
        card.setMaximumWidth(282)
        g.addWidget(label("通过 USB 读卡器导入","h"))
        g.addWidget(label("01   将相机切换到 USB 读卡器模式，使用数据线连接并开机。","muted",True))
        g.addWidget(label("02   点「读取相机目录」，选取照片、RAF 或视频。程序只列出 Windows 实际可见的槽位。","muted",True))
        g.addWidget(label("03   选择本机目录导入。同名文件会跳过，卡上原件保留。","muted",True))
        g.addSpacing(6)
        g.addWidget(rule())
        g.addWidget(label("读卡器盘符","strong"))
        self.drives=Combo(["尚未检测"])
        self.drive=btn("浏览照片",self.browse_drive,"media")
        self.drive.setEnabled(False)
        g.addWidget(self.drives)
        g.addWidget(self.drive)
        g.addStretch(1)
        line.addWidget(scroll(card,255))
        return body

    def _live(self):
        body=QWidget()
        line=layout(body,H,gap=14)
        left=QVBoxLayout()
        left.setSpacing(8)
        self.live=Photo("选择「开始取景」，仅打开富士 X Webcam。")
        self.live.names=("参考帧","实时")
        left.addWidget(self.live,1)
        self.live_meta=Elide("尚未接收有效画面。")
        left.addLayout(row((self.live_meta,1),ZoomBar(self.live)))
        line.addLayout(left,1)
        box1,r=box(15,10)
        box1.setFixedWidth(270)
        r.addWidget(label("实时取景","h"))
        r.addWidget(label("请使用 USB 联机拍摄自动、静态单张。X Webcam 工作时，机身菜单会被锁定。","hint",True))
        self.start_button=btn("开始取景",self.start,"play","primary")
        self.stop_button=btn("停止取景",self.request_stop,"stop")
        self.stop_button.setEnabled(False)
        r.addWidget(self.start_button)
        r.addWidget(self.stop_button)
        r.addWidget(rule())
        self.fix=btn("固定当前参考帧",self.set_reference,"split")
        self.release=btn("取消对照",self.clear_ref,"reset")
        self.frame_export=btn("保存当前帧 PNG",self.save_frame,"export")
        self.clip=label("等待获取取景画面。","muted",True)
        r.addWidget(self.fix)
        r.addWidget(self.release)
        r.addWidget(self.frame_export)
        r.addWidget(self.clip)
        r.addWidget(label("取景帧为预览分辨率。要查看机内拍后处理，请导入直出 JPEG。","sub",True))
        r.addStretch(1)
        self.enable_frame(False)
        rail=scroll(box1,282)
        rail.setMaximumWidth(282)
        line.addWidget(rail)
        return body

    def select_page(self,k):
        self.pages.setCurrentIndex(k)
        self.open_button.setVisible(k==0)
    def enable_frame(self,active):
        self.fix.setEnabled(active)
        self.frame_export.setEnabled(active)
        self.release.setEnabled(self.ref is not None)
    def set_mode(self,value):
        self.mode=value
        available=not bool(value)
        self.scan_button.setEnabled(available)
        self.open_button.setEnabled(available)
        self.start_button.setEnabled(available)
        self.abort.setVisible(value=="copy")
        self.abort.setEnabled(True)
        self.stop_button.setEnabled(value=="live")
        self.tabs.setEnabled(available)
        self.changed()

    def _error(self,error):
        self.set_mode("")
        self.fail(error)
    def detect(self):
        if self.mode:return
        self.set_mode("probe")
        def done(r):
            self.set_mode("")
            devices=r.get("devices",[])
            self.sources[0].setText("、".join(i["name"] for i in devices) or "未识别富士设备")
            self.sources[1].setText(r["wpd"]["message"])
            self.sources[2].setText("已列出 X Webcam" if r["webcam"]["available"] else "未列出视频源")
            self.drives.clear()
            self.drives.addItems(r["drives"] or ["未检测到读卡器"])
            self.drive.setEnabled(bool(r["drives"]))
            self.detail.setText(r["summary"])
            self.message.setText("  ·  ".join(r["warnings"]) or "已刷新设备状态。重新连接后请重新读取相机目录。")
            self.accept_listing({"media":[],"slots":[],"message":"请重新读取目录。"},False)
        self.run("检测本机相机与取景源",connect.probe,done,fail=self._error,key="camera")
    def browse_drive(self):
        if self.drive.isEnabled():self.main.switch("media").load(self.drives.currentText())

    def listing(self):
        if self.mode:return
        self.set_mode("list")
        self.data=[]
        fill(self.items,[])
        self.run("读取相机目录",connect.list_media,self.accept_listing,fail=self._error,key="camera")
    def accept_listing(self,result,announce=True):
        self.data=result["media"]
        fill(self.items,[(e["slot"],e["name"],e["kind"],size_str(e["size"]),e["modified"]) for e in self.data])
        self.set_mode("")
        if announce:
            self.sources[1].setText(" / ".join("槽 "+str(n) for n in result["slots"]) or "未列出可用槽位")
            self.detail.setText(result["message"])
            self.message.setText("  ·  ".join(result["warnings"]) or "选择要导入的照片或视频。")
        self.filter()
    def all_visible(self):
        self.items.selectAll()
        self.changed()
    def filter(self,*_):
        q=self.seek.text().casefold().strip()
        n=self.slots.currentIndex()
        for i,r in enumerate(self.data):
            yes=q in (r["name"]+" "+r["folder"]).casefold() and (not n or str(n)==str(r["slot"]))
            self.items.setRowHidden(i,not yes)
        self.changed()
    def changed(self):
        rows=[i for i in chosen(self.items) if i<len(self.data)]
        self.copy.setEnabled(bool(rows) and not self.mode)
        self.stats.setText(f"共 {len(self.data)} 项    ·    已选 {len(rows)} 项    ·    "+size_str(sum((self.data[i]["size"] or 0) for i in rows)))
    def receive(self):
        selected=[self.data[i] for i in chosen(self.items)]
        if not selected or self.mode:return
        folder=open_folder(self,"选择本机导入位置")
        if not folder:return
        self.import_media(selected,folder)
    def import_media(self,selected,folder):
        folder=store.safe_local(folder)
        self.stopping.clear()
        self.set_mode("copy")
        def work(report):
            return connect.import_selected(selected,folder,stop_event=self.stopping,
                on_progress=lambda e:report(f"接收   {e['done']} / {e['total']}    {e['name']}"))
        def done(r):
            self.set_mode("")
            note=("已停止    " if r["cancelled"] else "")+f"新导入 {len(r['copied'])} 项，跳过 {len(r['skipped'])} 项。"
            self.message.setText(note)
            self.say(note)
            if r["copied"]:
                self.last_dest=folder
                self.to_folder.show()
            if r["warnings"]:self.fail("\n".join(r["warnings"][:10]))
        self.run("开始接收照片",work,done,key="camera",progress=True,fail=self._error)
    def to_gallery(self):
        if self.last_dest:self.main.switch("media").load(self.last_dest)

    def request_stop(self):
        if self.mode not in ("copy","live"):return
        self.stopping.set()
        self.engine.stop()
        self.abort.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.message.setText("正在等待当前操作结束。")

    def start(self):
        if self.mode:return
        self.session+=1
        s=self.session
        self.stopping.clear()
        self.clear_ref()
        self.wipe("正在连接 X Webcam…")
        self.set_mode("live")
        self.tick.start()
        self.message.setText("正在打开取景。离开本页将停止取景。")
        def push(frame,meta):
            with self.guard:
                if not self.stopping.is_set():self.newest=(s,frame.copy(),meta)
        def status_update(event):
            if self.stopping.is_set():self.engine.stop()
            if event["status"] not in ("receiving","freeze_candidate"):
                with self.guard:self.newest=None
            self.status.emit(s,event)
        def capture():
            if self.stopping.is_set():
                return {"status":"stopped","message":"已停止。"}
            return self.engine.start(push,status_update)
        def done(r):
            self.tick.stop()
            self.wipe(r["message"])
            self.set_mode("")
            self.detail.setText(r["message"])
            self.sources[2].setText("已停止" if r["status"]=="stopped" else "未接收到画面")
        def failed(ex):
            self.tick.stop()
            self.wipe(str(ex))
            self._error(ex)
        self.run("USB 实时取景",capture,done,fail=failed,key="camera")

    def hideEvent(self,e):
        if self.mode=="live":self.request_stop()
        super().hideEvent(e)
    def wipe(self,text):
        self.captured=None
        self.enable_frame(False)
        with self.guard:self.newest=None
        self.live.hint=text
        self.live.show_pair(None)
        self.live_meta.setText(text)
        self.clip.setText("等待有效画面。")

    def state(self,session,info):
        if session!=self.session or self.mode!="live":return
        key=info["status"]
        self.detail.setText(info["message"])
        if key not in ("receiving","freeze_candidate"):
            # The callback already discarded old frames in the producer.
            # Do not discard a newer frame queued since then.
            self.captured=None
            self.enable_frame(False)
            self.live.hint=info["message"]
            self.live.show_pair(None)
            self.live_meta.setText(info["message"])
            self.clip.setText("等待有效画面。")
        self.sources[2].setText({"receiving":"已收到有效帧","standby":"等待相机",
            "freeze_candidate":"画面静止","camera_warning":"相机警告"}.get(key,"正在连接"))
    def flush(self):
        if self.stopping.is_set():self.engine.stop()
        with self.guard:
            item=self.newest
            self.newest=None
        if item is None or item[0]!=self.session or self.stopping.is_set():return
        _,frame,meta=item
        valid=bool(meta.get("usable",False))
        self.captured=frame if valid else None
        if self.ref is not None and self.ref.size!=frame.size:self.ref=None
        self.live.mode(2 if self.ref else 1)
        self.live.show_pair(self.ref or frame,frame)
        self.enable_frame(valid)
        self.live_meta.setText(f"{frame.width} × {frame.height}     第 {meta['seq']} 帧    ·   丢帧 {meta['dropped']}")
        if not valid:
            self.clip.setText("画面静止，暂停分析。")
            return
        small=np.asarray(frame.convert("RGB").resize((160,100)),np.float32)
        y=small@np.array([.213,.715,.072],np.float32)
        text=f"平均亮度  {np.mean(y):.1f}     高光占比  {np.mean(y>=240)*100:.1f}%"
        if self.ref:
            ref=np.asarray(self.ref.convert("RGB").resize((160,100)),np.float32)
            text+=f"\n相对参考帧平均通道差  {np.abs(small-ref).mean():.1f}"
        self.clip.setText(text)
    def set_reference(self):
        if self.captured is not None:
            self.ref=self.captured.copy()
            self.live.reset()
            self.release.setEnabled(True)
    def clear_ref(self):
        self.ref=None
        self.live.mode(1)
        self.release.setEnabled(False)
        if self.captured is not None:self.live.show_pair(self.captured)
    def save_frame(self):
        if self.captured is None:return
        frame=self.captured.copy()
        dest=QFileDialog.getSaveFileName(self,"保存当前取景帧",
            "GFX-Live-"+datetime.now().strftime("%Y%m%d-%H%M%S")+".png","PNG (*.png)")[0]
        if not dest:return
        store.safe_local(Path(dest).parent)
        buf=io.BytesIO()
        frame.save(buf,format="PNG")
        store.save_bytes(dest,buf.getvalue())
        self.message.setText("保存的是取景帧   ·   "+dest)
