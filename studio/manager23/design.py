"""Shoulder display editor. The six raster files and profile pair are independent drafts."""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path
import json
import io
import math
from PySide6.QtCore import QDate

from ui import *
import store
import walls


class Shoulder(QWidget):
    drag=Signal(float,float)
    zoom=Signal(int)
    def __init__(self):
        super().__init__()
        self.setMinimumSize(250,197)
        self.source=None
        self.cropped=None
        self.dim=None
        self.origin=None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setAccessibleName("肩屏实时预览，拖动画面调整铺满构图。")
    def set(self,image,dim=None):
        self.dim=dim
        self.source=pix(image) if image else None
        self.setCursor(Qt.CursorShape.OpenHandCursor if dim else Qt.CursorShape.ArrowCursor)
        self.update()
    def canvas(self):
        k=max(.1,min((self.width()-46)/304,(self.height()-46)/230,2.8))
        rect=QRectF(0,0,304*k,230*k)
        rect.moveCenter(QRectF(self.rect()).center())
        return rect
    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        screen=self.canvas()
        p.setPen(QPen(QColor("#3c4248"),1))
        p.setBrush(QColor("#131619"))
        p.drawRoundedRect(screen.adjusted(-16,-16,16,16),16,16)
        p.setBrush(QColor("#0a0b0d"))
        p.setPen(QPen(QColor("#2c2f34")))
        p.drawRoundedRect(screen.adjusted(-7,-7,7,7),9,9)
        if self.source:
            q=QPainterPath()
            q.addRoundedRect(screen,4,4)
            p.setClipPath(q)
            p.drawPixmap(screen,self.source,QRectF(self.source.rect()))
        p.end()
    def mousePressEvent(self,e):
        if self.dim and self.canvas().contains(e.position()) and e.button()==Qt.MouseButton.LeftButton:
            self.origin=(e.position(),self.dim)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
    def mouseMoveEvent(self,e):
        if self.origin:
            start,(x,y,overflow_x,overflow_y)=self.origin
            offset=e.position()-start
            rect=self.canvas()
            def move(v,d,extent):
                return max(0,min(1,v-d/extent)) if extent>0 else v
            self.drag.emit(move(x,offset.x(),rect.width()*overflow_x),
                           move(y,offset.y(),rect.height()*overflow_y))
    def mouseReleaseEvent(self,e):
        self.origin=None
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.dim else Qt.CursorShape.ArrowCursor)
    def wheelEvent(self,e):
        if self.dim:
            self.zoom.emit(5 if e.angleDelta().y()>0 else -5)
            e.accept()
        else:e.ignore()


def source_set(paths):
    items=[Path(p) for p in paths]
    if len(items)==1 and items[0].suffix.lower()==".bin":
        return None,walls.compile_paths(items,walls.Framing())
    if len(items)==1:
        frames=walls.read_input(items[0])
    elif len(items)==4:
        frames=[walls.read_input(p)[0] for p in items]
        if any(pic.size!=frames[0].size for pic in frames):
            raise ValueError("顺序帧尺寸需一致。")
    else:
        raise ValueError("请选择一张图片、一段动图或四张顺序帧。")
    return frames,None


class Design(Page):
    def __init__(self,main):
        super().__init__(main,"肩屏设计","6 个位置")
        self.actions.addWidget(btn("导入素材",self.browse,"folder"))
        self.actions.addWidget(btn("导出 BIN",self.export,"export"))
        self.actions.addWidget(btn("存入草稿",self.save,"save","primary"))
        self.slot=0
        self.generation=0
        self.pause=True
        self.dirty=False
        self.file_dirty=False
        self.cfg_dirty=False
        self.inputs=None
        self.source_name=""
        self.raw=None
        self.basis=None
        self.frames=[]
        self.frame=0
        self.cfg_index=0
        self.profiles,self.day=walls.parse_config(self.lib.bytes(walls.FILES[-1]))
        self.tick=QTimer(self)
        self.tick.timeout.connect(self.step)
        self.changed=QTimer(self)
        self.changed.setSingleShot(True)
        self.changed.timeout.connect(self.rebuild)
        self.left=QVBoxLayout()
        self.left.setSpacing(12)
        self.content.addLayout(self.left,1)
        screen,l=box(12,4,"well")
        self.position=label("01","pill")
        self.src_text=Elide("人像","strong")
        self.info=label("","muted")
        self.inverse=QCheckBox("反色预览")
        self.inverse.toggled.connect(self.refresh)
        l.addLayout(row(self.position,(self.src_text,1),self.info,self.inverse))
        self.display=Shoulder()
        self.display.drag.connect(self.drag)
        self.display.zoom.connect(self.zoom_by)
        l.addWidget(self.display,1)
        self.guidance=Elide("","sub")
        self.meter=label("","token")
        l.addLayout(row((self.guidance,1),self.meter))
        self.left.addWidget(screen,1)
        self.tiles=[]
        rack,r=box(12,9)
        r.addLayout(row(label("机内图库","h"),None,label("WALL LIBRARY     01–06","sub")))
        bar=QHBoxLayout()
        bar.setSpacing(6)
        self.group=QButtonGroup(self)
        for i in range(6):
            v=QWidget()
            t=layout(v,gap=3)
            b=btn("",kind="slot")
            b.setCheckable(True)
            b.setFixedHeight(62)
            b.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            self.group.addButton(b,i)
            self.tiles.append(b)
            t.addWidget(b)
            t.addWidget(label(f"{i+1:02}","muted",align=MID))
            bar.addWidget(v,1)
        self.group.idClicked.connect(self.switch_tile)
        r.addLayout(bar)
        self.left.addWidget(rack)
        self.msg=Elide("这里只修改本机草稿。在「版本与备份」中同步到卡。","muted")
        self.left.addLayout(row((self.msg,1),btn("同步资源  ›",self.to_card,kind="plain")))
        controls=QWidget()
        rail=layout(controls,m=(0,0,2,1),gap=11)
        self.tabs=Segments(["构图","仪表盘","日期"])
        rail.addWidget(self.tabs)
        self.stack=QStackedWidget()
        self.tabs.changed.connect(self.show_section)
        self.stack.addWidget(self._framing())
        self.stack.addWidget(self._dashboard())
        self.stack.addWidget(self._date())
        rail.addWidget(self.stack,1)
        recipe,p=box(13,8)
        p.addWidget(label("播放与叠加预览","h"))
        self.motion=Combo(walls.MOTION)
        self.motion.currentIndexChanged.connect(self.start_motion)
        self.hud=Combo(walls.PANEL)
        self.hud.currentIndexChanged.connect(self.refresh)
        p.addLayout(row((self.motion,1),(self.hud,1)))
        p.addWidget(label("机内在 WALL MOTION 和 DASHBOARD 选择播放方式。参数读数为示例。","sub",True))
        rail.addWidget(recipe)
        self.controls=controls
        self.controls.setFixedWidth(324)
        self.content.addWidget(controls)
        self.reload_tiles()
        self.load_slot(0)

    def _framing(self):
        q,l=box(14,10)
        l.addLayout(row(label("构图与显影","h"),None,btn("复位",self.reset,"reset","plain")))
        self.mode=Segments(["居中铺满","完整显示"])
        self.mode.changed.connect(self.edit)
        self.scale=Range("缩放",100,350,100,"%")
        self.tx=Range("横向位置",0,100,50,"%")
        self.ty=Range("纵向位置",0,100,50,"%")
        self.level=Range("黑白阈值",1,255,134)
        self.dither=QCheckBox("抖动")
        self.invert=QCheckBox("反转黑白")
        for item in (self.mode,self.scale,self.tx,self.ty,self.level):
            l.addWidget(item)
            if item is not self.mode:item.changed.connect(self.edit)
        for toggle in (self.dither,self.invert):toggle.toggled.connect(self.edit)
        l.addLayout(row(self.dither,self.invert,None))
        self.explain=label("可在左侧直接拖动或滚轮缩放。","muted",True)
        l.addWidget(self.explain)
        l.addStretch(1)
        l.addWidget(btn("恢复此位置内置素材",self.restore))
        return scroll(q)

    def rebuild(self):
        self.changed.stop()
        if not self.inputs:return self.raw is not None
        restart=not self.frames
        try:
            f=self.value()
            data=self.basis[1] if self.basis and self.basis[0]==f else walls.compile_file(self.inputs,f)
            self.frames=walls.unpack(data)
            self.raw=data
        except ValueError as exc:
            self.frames=[]
            self.tick.stop()
            self.placement()
            self.display.set(None)
            self.raw=None
            self.guidance.setText(str(exc))
            return False
        if restart:self.start_motion()
        else:self.refresh()
        return True

    def restore(self):
        if not self.ensure_saved():return
        k=self.slot
        self.source_name=walls.NAMES[k]
        self.inputs=walls.read_input(walls.SOURCE) if k==0 else None
        self.raw=(walls.BUNDLED/walls.STILLS[k]).read_bytes()
        self.set_value(walls.Framing())
        self.basis=(self.value(),self.raw) if k==0 else None
        self.prepare_view()
        self.mark(file=True)

    def browse(self):
        files=QFileDialog.getOpenFileNames(self,"一张静图、一段动画或四张顺序帧","",WALL_FILTER)[0]
        if not files or not self.ensure_saved():return
        self.load_files(files)

    def load_files(self,files):
        files=[Path(k) for k in files]
        self.generation+=1
        token=self.generation
        def ready(returned):
            if token!=self.generation:return
            self.changed.stop()
            self.inputs,self.raw=returned
            self.basis=None
            if len(files)==1 and files[0].resolve()==walls.SOURCE.resolve():
                self.basis=(walls.Framing(),(walls.BUNDLED/walls.STILLS[0]).read_bytes())
            self.source_name=files[0].name+("  等四张" if len(files)==4 else "")
            self.set_value(walls.Framing())
            self.mark(file=True)
            self.prepare_view()
            self.rebuild()
            self.tabs.set(0)
            self.show_section(0)
        self.run("载入肩屏素材",lambda:source_set(files),ready)

    def config(self):
        return walls.config_bytes(self.profiles,self.day)

    def save(self):
        try:
            cfg=self.config()
            if not self.rebuild():raise ValueError("画面全黑或全白，请调整阈值或重新构图。")
            if self.file_dirty:
                key=walls.STILLS[self.slot]
                if self.inputs:
                    base=store.mkdir(self.lib.frame_sources/store.now())
                    for i,pic in enumerate(self.inputs):
                        encoded=io.BytesIO()
                        pic.save(encoded,"PNG")
                        store.save_bytes(base/f"{i}.png",encoded.getvalue())
                    store.save_bytes(base/"wall.bin",self.raw)
                    meta={"dir":base.name,"n":len(self.inputs),"frame":asdict(self.value()),"label":self.source_name}
                    store.save_bytes(self.lib.frame_sources/(key+".json"),store.json_data(meta),replace=True)
                self.lib.store(key,self.raw)
                self.reload_tiles()
            if self.cfg_dirty:self.lib.store("GFXCFG.BIN",cfg)
            self.dirty=self.file_dirty=self.cfg_dirty=False
            self.mark()
            self.say("本机草稿已保存。动画速度、仪表盘选项和反色预览在机内选择。")
            return True
        except Exception as exc:
            self.fail(exc)
            return False

    def export(self):
        if not self.rebuild():
            self.fail("请先调整画面。")
            return
        dst=QFileDialog.getSaveFileName(self,"导出当前壁纸",walls.STILLS[self.slot],"肩屏壁纸 (*.bin)")[0]
        if dst:
            try:
                store.safe_local(Path(dst).parent)
                if Path(dst).suffix.lower()!=".bin":raise ValueError("请以 .BIN 结尾。")
                store.save_bytes(dst,self.raw)
                self.say("已导出二值壁纸  ·  "+dst)
            except Exception as e:self.fail(e)

    def to_card(self):
        if self.ensure_saved():self.main.switch("boot")

    def show_section(self,k):
        self.stack.setCurrentIndex(k)
        if k==1:self.hud.setCurrentIndex(3+self.cfg_index)

    def value(self):
        return walls.Framing(self.scale.value()/100,self.tx.value()/100,self.ty.value()/100,
                             self.level.value(),self.invert.isChecked(),self.dither.isChecked(),
                             self.mode.index()==0)

    def set_value(self,v):
        pre=self.pause
        self.pause=True
        self.scale.set(round(v.ratio*100))
        self.tx.set(round(v.x*100))
        self.ty.set(round(v.y*100))
        self.level.set(v.threshold)
        self.mode.set(int(not v.cover))
        self.invert.setChecked(v.invert)
        self.dither.setChecked(v.dither)
        self.pause=pre

    def reset(self):
        self.set_value(walls.Framing())
        self.edit()
    def drag(self,x,y):
        if not self.inputs or self.pause:return
        self.pause=True
        self.tx.set(round(x*100))
        self.ty.set(round(y*100))
        self.pause=False
        self.edit()
    def zoom_by(self,d):
        if self.inputs and not self.pause:self.scale.set(self.scale.value()+d)

    def edit(self,*_):
        if self.pause or not self.inputs:return
        self.mark(file=True)
        self.raw=None
        self.changed.start(24)

    def mark(self,file=False,cfg=False):
        self.file_dirty|=file
        self.cfg_dirty|=cfg
        self.dirty=self.file_dirty or self.cfg_dirty
        self.msg.setText("有调整尚未存入草稿" if self.dirty else "草稿已保存到本机。同步后请重新加载 SD 版。")

    def show_profile(self,k):
        pre=self.pause
        self.pause=True
        self.cfg_index=k
        a,b,m=self.profiles[k]
        self.which.set(k)
        self.gauges.set(a-1)
        self.align.set(b)
        for i,check in enumerate(self.fields):check.setChecked(bool(m&(1<<i)))
        self.pause=pre

    def pick_profile(self,k):
        self.show_profile(k)
        self.hud.setCurrentIndex(3+k)
        self.refresh()

    def reset_profiles(self):
        self.profiles=walls.parse_config((walls.BUNDLED/"GFXCFG.BIN").read_bytes())[0]
        self.pick_profile(self.cfg_index)
        self.mark(cfg=True)

    def change_profile(self,*_):
        if self.pause:return
        mask=sum((1<<i) for i,box in enumerate(self.fields) if box.isChecked())
        if not mask:
            self.show_profile(self.cfg_index)
            self.say("请保留至少一个仪表字段。")
            return
        self.profiles[self.cfg_index]=(self.gauges.index()+1,self.align.index(),mask)
        self.hud.setCurrentIndex(3+self.cfg_index)
        self.mark(cfg=True)
        self.refresh()

    def change_date(self,*_):
        if self.pause:return
        manual=self.dates.index()==1
        self.fixed.setEnabled(manual)
        self.day=self.fixed.date().toString("yyyy-MM-dd") if manual else ""
        self.mark(cfg=True)

    def step(self):
        self.frame+=1
        self.refresh()

    def start_motion(self,*_):
        self.frame=0
        self.tick.stop()
        if self.pause:return
        m=self.motion.currentIndex()
        if self.isVisible() and (m>=4 or m and len(self.frames)>1):
            self.tick.start((0,2000,1000,500,500,500)[m])
        self.refresh()

    def hideEvent(self,e):
        self.tick.stop()
        super().hideEvent(e)
    def showEvent(self,e):
        super().showEvent(e)
        self.start_motion()

    def placement(self):
        dims=None
        if self.inputs and self.mode.index()==0:
            f=self.value()
            w,h=(304,230) if len(self.inputs)==1 else (152,115)
            _,_,a,b=f.placement(*self.inputs[0].size,w,h)
            dims=(f.x,f.y,a/w-1,b/h-1)
            self.tx.setEnabled(a>w)
            self.ty.setEnabled(b>h)
        else:
            self.tx.setEnabled(False)
            self.ty.setEnabled(False)
        self.scale.setEnabled(bool(dims))
        return dims

    def refresh(self,*_):
        if self.pause or not self.frames:return
        ix=self.hud.currentIndex()
        selected=(None,(1,0,75),(2,2,195),*self.profiles)[ix]
        motion=self.motion.currentIndex()
        result=walls.preview(self.frames,motion,self.frame,selected,self.inverse.isChecked())
        dims=self.placement()
        self.display.set(result,dims)
        num=len(self.frames)
        self.info.setText("304 × 230" if num==1 else "152 × 115   × 4 帧")
        pos=self.frame%4+1 if num==4 and 1<=motion<=3 else 1
        self.meter.setText(f"{pos:02} / 04" if num==4 else "1 BIT")
        self.guidance.setText("静态素材可选飘雪或环绕。" if num==1 and motion in (1,2,3)
            else "动态素材按四帧循环，静态或特效模式使用首帧。" if num==4
            else "拖动调整取景，滚轮缩放。" if dims
            else "二值图预览   /   选「导入素材」可替换当前图片。")

    def reload_tiles(self):
        for i,b in enumerate(self.tiles):
            frames=walls.unpack(self.lib.bytes(walls.STILLS[i]))
            b.setIcon(QIcon(pix(frames[0])))
            b.setIconSize(QSize(66,50))
            b.setToolTip(f"壁纸 {i+1:02}   ·   "+("四帧动画" if len(frames)>1 else "静图"))

    def ensure_saved(self):
        if not self.dirty:return True
        dlg=QMessageBox(self)
        dlg.setWindowTitle("保留更改")
        dlg.setText("当前壁纸或配置有更改。存到本机后继续吗？")
        save=dlg.addButton("保存",QMessageBox.ButtonRole.AcceptRole)
        discard=dlg.addButton("舍弃",QMessageBox.ButtonRole.DestructiveRole)
        dlg.addButton("返回",QMessageBox.ButtonRole.RejectRole)
        dlg.setDefaultButton(save)
        dlg.exec()
        if dlg.clickedButton()==save:return self.save()
        if dlg.clickedButton()==discard:
            self.load_slot(self.slot)
            return True
        return False

    def switch_tile(self,k):
        if k==self.slot:return
        if self.ensure_saved():self.load_slot(k)
        else:self.tiles[self.slot].setChecked(True)

    def load_slot(self,k):
        self.pause=True
        self.slot=k
        self.generation+=1
        self.tick.stop()
        self.changed.stop()
        self.tiles[k].setChecked(True)
        self.position.setText(f"{k+1:02}")
        self.raw=self.lib.bytes(walls.STILLS[k])
        self.profiles,self.day=walls.parse_config(self.lib.bytes("GFXCFG.BIN"))
        self.show_profile(self.cfg_index)
        self.dates.set(int(bool(self.day)))
        self.fixed.setEnabled(bool(self.day))
        if self.day:self.fixed.setDate(QDate.fromString(self.day,"yyyy-MM-dd"))
        self.source_name=walls.NAMES[k] if self.raw==(walls.BUNDLED/walls.STILLS[k]).read_bytes() else "本机草稿"
        self.inputs=None
        self.basis=None
        self.set_value(walls.Framing())
        # Editing information is local only. Reattach it only when its compiled
        # image still matches the selected asset (it may have been restored).
        aux=self.lib.frame_sources/(walls.STILLS[k]+".json")
        if aux.is_file():
            try:
                state=json.loads(store.clean(aux).read_text("utf8"))
                base=store.clean(self.lib.frame_sources/state["dir"],True)
                if (base.parent==self.lib.frame_sources
                  and store.clean(base/"wall.bin").read_bytes()==self.raw and state["n"] in (1,4)):
                    imgs=[]
                    for i in range(state["n"]):imgs.extend(walls.read_input(store.clean(base/f"{i}.png")))
                    f=walls.Framing(**state["frame"])
                    f.placement(*imgs[0].size,304,230)
                    self.inputs=imgs
                    self.basis=(f,self.raw)
                    self.source_name=state["label"]
                    self.set_value(f)
            except (ValueError,TypeError,KeyError,AttributeError,OSError):
                self.say("构图源文件不可用，已载入完整的肩屏图。")
        if k==0 and self.raw==(walls.BUNDLED/walls.STILLS[0]).read_bytes() and self.inputs is None:
            self.inputs=walls.read_input(walls.SOURCE)
            self.basis=(walls.Framing(),self.raw)
        self.dirty=self.cfg_dirty=self.file_dirty=False
        self.pause=False
        self.prepare_view()
        self.msg.setText("在本机编辑并保存草稿。同步资源需单独确认。")

    def prepare_view(self):
        self.src_text.setText(self.source_name)
        can_crop=bool(self.inputs)
        for v in (self.mode,self.level,self.dither,self.invert):v.setEnabled(can_crop)
        self.explain.setText("灰色轴表示这一方向已完整入画。放大就能平移。" if can_crop
            else "当前为已编译的二值图。导入原图可调整构图和阈值。")
        self.frames=walls.unpack(self.raw) if self.raw else []
        self.motion.setCurrentIndex(2 if len(self.frames or self.inputs or ())==4 else 0)
        self.start_motion()

    def _dashboard(self):
        q,l=box(14,10)
        l.addWidget(label("自定义仪表盘","h"))
        self.which=Segments(["自定义 A","自定义 B"])
        self.which.changed.connect(self.pick_profile)
        self.gauges=Segments(["参数栏","拨盘"])
        self.gauges.changed.connect(self.change_profile)
        self.align=Segments(["靠下","靠上","居中"])
        self.align.changed.connect(self.change_profile)
        for item in (self.which,self.gauges,self.align):l.addWidget(item)
        l.addWidget(rule())
        l.addWidget(label("显示字段","strong"))
        grid=QGridLayout()
        grid.setVerticalSpacing(6)
        self.fields=[]
        for i,name in enumerate(walls.LABELS):
            b=QCheckBox(name)
            b.toggled.connect(self.change_profile)
            self.fields.append(b)
            grid.addWidget(b,i//2,i%2)
        l.addLayout(grid)
        l.addWidget(label("选择 1 至 8 项。自动 ISO 显示 AUTO。滤镜、强度和去雾取自扩展设置。","muted",True))
        l.addStretch(1)
        l.addWidget(btn("恢复两套默认仪表盘",self.reset_profiles))
        return scroll(q)

    def _date(self):
        q,l=box(14,11)
        l.addWidget(label("机内印相日期","h"))
        self.dates=Segments(["相机日期","手动指定"])
        self.dates.changed.connect(self.change_date)
        l.addWidget(self.dates)
        self.fixed=QDateEdit(QDate.currentDate())
        self.fixed.setDisplayFormat("yyyy-MM-dd")
        self.fixed.setDateRange(QDate(2000,1,1),QDate(2099,12,31))
        self.fixed.setCalendarPopup(True)
        self.fixed.dateChanged.connect(self.change_date)
        l.addWidget(self.fixed)
        l.addWidget(label("相机日期由机身时钟提供。手动日期会持续印在新照片上，直到改回相机日期并重新同步。","muted",True))
        l.addWidget(label("机内在 DATE IMPRINT 选择样式。电脑导出使用暗房中的日期设置。","muted",True))
        l.addStretch(1)
        l.addWidget(label("日期与两套仪表盘共用 GFXCFG.BIN。","sub",True))
        return scroll(q)
