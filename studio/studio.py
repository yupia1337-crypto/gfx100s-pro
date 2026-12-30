"""GFX Color Studio. Everything stays on this computer."""
import sys
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
from pathlib import Path
import traceback
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, Slot, QTimer, QRect, QSize
from PySide6.QtGui import QImage, QPainter, QColor, QFontDatabase
from PySide6.QtWidgets import (QApplication, QWidget, QFileDialog, QMessageBox, QLabel,
    QPushButton, QComboBox, QSlider, QCheckBox, QVBoxLayout, QHBoxLayout, QFrame,
    QDialog, QDialogButtonBox, QInputDialog, QMenu, QPlainTextEdit, QScrollArea)
import looks as L
import import_looks as imports
import lightroom_chart
import slot_store as slots
import preflight
if __name__=='__main__':
    sys.modules.setdefault('studio',sys.modules[__name__])

PHOTO = '照片 (*.RAF *.raf *.tif *.tiff *.jpg *.jpeg *.png *.webp)'
SAMPLE = L.HOME/'samples'/'4495.RAF'
STYLE = """
QWidget { background:#16191d; color:#ecedeb; font:14px 'Microsoft YaHei UI'; }
QLabel#logo {font-size:20px;font-weight:700}
QLabel#dim {color:#99a5b2;font-size:13px}
QLabel#value {color:#f8b588; font: bold 14px 'Consolas'}
QFrame#panel {border:1px solid #34373b; border-radius:10px; background:#202329}
QFrame#panel QLabel,QCheckBox {background:transparent}
QCheckBox {spacing:8px; min-height:22px}
QCheckBox::indicator {width:15px;height:15px;border-radius:3px;border:1px solid #87909c;background:#16191d}
QCheckBox::indicator:hover {border-color:#f8b484}
QCheckBox::indicator:checked {border-color:#f8b484;background:#f8b484;image:url("__GFX_CHECK__")}
QComboBox,QPushButton {border:1px solid #42484f; border-radius:6px; background:#282d34; padding:7px 12px}
QComboBox {font-size:16px;font-weight:600}
QComboBox QAbstractItemView {background:#202329; selection-background-color:#814d38; padding:8px}
QPushButton:hover,QComboBox:hover {background:#353c45}
QPushButton#main {color:#1e1812;background:#f8b484;font-weight:bold;border:none;padding:10px}
QPushButton#main:hover {background:#ffc9a6}
QPushButton:disabled {color:#83878b}
QSlider {background:transparent;min-height:18px}
QSlider::groove:horizontal {height:4px; background:#444b53;border-radius:2px}
QSlider::handle:horizontal {background:#f5f3ee; margin:-5px 0;width:14px; border-radius:7px}
QSlider::sub-page:horizontal {background:#d9976f;border-radius:2px}
QToolTip {background:#262a2f;color:white}
QScrollBar {background:#202329}
QScrollBar::handle {background:#657282;border-radius:5px;min-height:24px;min-width:24px}
QScrollBar::handle:hover {background:#98a7b6}
""".replace('__GFX_CHECK__',(L.HOME/'check.svg').as_posix())

def chart():
    # Synthetic RGB reference including smooth shadows, a hue sweep and skin-like patches.
    t = np.linspace(0.,1.,840,dtype=np.float32)
    hsv = np.array([np.clip(abs(t*6-k)-1,0,1) for k in (3,4,2)])
    rgb = np.stack([hsv[0],1-hsv[1],1-hsv[2]],1)
    ramp = rgb[None,:,:]*np.linspace(.1,1.,145)[:,None,None]
    pastel = 1-(1-rgb[None,:,:])*np.linspace(1.,.03,108)[:,None,None]
    palette = np.array([[53,39,35],[95,62,48],[146,91,72],[187,126,103],[221,167,138],
        [246,204,177],[229,200,137],[112,141,99],[60,103,92],[40,68,89],[97,143,172],[168,205,224]])/255
    patches = np.repeat(np.repeat(palette,70,0)[None,:,:],96,0)
    gray = np.broadcast_to(t.reshape(1,-1,1),(70,840,3))
    bars = np.round(gray*11)/11
    return np.concatenate((ramp,pastel,patches,gray,bars)).astype(np.float32)

def qimage(a):
    buf = np.ascontiguousarray(np.clip(a*255+.5,0,255).astype(np.uint8))
    h,w=buf.shape[:2]
    return QImage(buf.data,w,h,buf.strides[0],QImage.Format.Format_RGB888).copy()

class Compare(QWidget):
    def __init__(self):
        super().__init__()
        self.a=self.b=None
        self.split=40
        self.setMinimumSize(390,280)
    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor('#0d0f12'))
        if self.a is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            sz=self.a.size().scaled(self.size()-QSize(24,24),Qt.AspectRatioMode.KeepAspectRatio)
            box=QRect(0,0,sz.width(),sz.height())
            box.moveCenter(self.rect().center())
            cut=box.left()+round(box.width()*self.split/100)
            p.drawImage(box,self.a)
            if self.b is not None:
                p.setClipRect(QRect(cut,box.top(),box.right()-cut+1,box.height()))
                p.drawImage(box,self.b)
                p.setClipping(False)
                if 0<self.split<100:
                    p.setPen(QColor('#fef6e4'))
                    p.drawLine(cut,box.top(),cut,box.bottom())
        p.end()

class Task(QThread):
    done = Signal(object)
    failed = Signal(str)
    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn=fn
    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as exc:
            traceback.print_exc()
            self.failed.emit(str(exc))

def label(text, name=''):
    w=QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(name)
    return w

def button(text, callback, primary=False):
    b=QPushButton(text)
    if primary:b.setObjectName('main')
    b.clicked.connect(callback)
    return b

def row(layout):
    box=QHBoxLayout()
    box.setSpacing(10)
    layout.addLayout(box)
    return box


def window_body(window,preferred,minimum):
    screen=(window.parent() or window).screen().availableGeometry().size()
    if QApplication.platformName()=='offscreen':
        # Virtual geometry is restricted to noninteractive layout checks.
        w,h=map(int,os.environ.get('GFX_LAYOUT_SCREEN','1920x1080').split('x'))
        screen=QSize(w,h)
    cap=screen-QSize(16,48)
    window.resize(QSize(*preferred).boundedTo(cap))
    window.setMinimumSize(QSize(670,420).boundedTo(cap))
    shell=QVBoxLayout(window)
    shell.setContentsMargins(0,0,0,0)
    scroll=QScrollArea()
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    content=QWidget()
    content.setMinimumSize(*minimum)
    scroll.setWidget(content)
    shell.addWidget(scroll)
    window.viewport_area=scroll
    return content

def confirm(parent, title, message):
    dialog = QMessageBox(parent)
    dialog.setWindowTitle(title)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(message)
    dialog.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
    dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
    return dialog.exec() == QMessageBox.StandardButton.Ok


class SlotDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('GFX PRO  ·  保存 33³ sRGB')
        self.setFixedWidth(530)
        layout=QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(label('仅换 LUT    /    机身名称和内嵌表不变。改名请用「六槽胶卷库」','dim'))
        self.target=QComboBox()
        self.target.addItems([f'{i+1}    {title}   ·   {name}.cube'
                              for i,(title,name) in enumerate(zip(L.LABELS,L.NAMES))])
        self.target.setCurrentIndex(L.NAMES.index(parent.slot_name))
        layout.addWidget(self.target)
        self.local=QCheckBox('保存本地输出')
        restore=parent.restore_kind if parent.combo.currentIndex()==6 else None
        self.local.setChecked(restore!='sync')
        layout.addWidget(self.local)
        self.sync=QCheckBox('同步到电脑上的测试包（请勿选择实卡）')
        self.automatic=parent.sync_path is None
        self.folder=slots.default_folder() if self.automatic else parent.sync_path
        auto_old=self.automatic and self.folder in slots.packages() and self.folder!=slots.CURRENT
        self.sync.setEnabled(self.folder is not None and not auto_old)
        self.sync.setChecked(self.sync.isEnabled() and parent.sync_enabled is True and not restore)
        layout.addWidget(self.sync)
        buttons=row(layout)
        buttons.addWidget(button('选择卡包或 LUTS…',self.browse))
        buttons.addWidget(button('使用 GFX PRO 目录',self.use_default))
        buttons.addWidget(button('对照已有表',self.compare))
        self.summary=label('')
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.summary.ensurePolished()
        layout.addWidget(label('同名旧表备份到 gfx-pro/import/history。可重新导入备份恢复。','dim'))
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.ok=actions.button(QDialogButtonBox.StandardButton.Save)
        self.ok.setText('核对并保存…')
        actions.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)
        self.sync.toggled.connect(self.refresh)
        self.local.toggled.connect(self.refresh)
        self.target.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.name=L.NAMES[self.target.currentIndex()]
        try:
            labels=slots.menu_names(self.folder)
        except (OSError,ValueError):
            labels=['名称待核对']*6
        for i,(title,name) in enumerate(zip(labels,L.NAMES)):
            self.target.setItemText(i,f'{i+1}    {title}   ·   {name}.cube')
        where='同步目录' if self.sync.isChecked() else '未同步'
        if self.folder and self.automatic and self.folder!=slots.CURRENT:
            where='仅手选可同步旧版'
        self.ok.setEnabled(self.sync.isChecked() or self.local.isChecked())
        local=f'本地输出\n{slots.OUTPUT/self.name}.cube' if self.local.isChecked() else '保留本地输出'
        self.summary.setText(local+'\n\n'+where+'  ·  '+slots.target_label(self.folder)+'\n'
                             +str(self.folder or '请检查版本、发布是否中断，或手选其他本地目录。'))
        self.summary.setMinimumHeight(max(122,self.summary.heightForWidth(self.width()-48)))

    def use_default(self):
        folder=slots.default_folder()
        if folder is None:
            QMessageBox.warning(self,'检查同步目录','未找到完整的 GFX PRO 发布包。请检查发布目录或手动选择。')
            return
        self.pick(folder,automatic=True)

    def compare(self):
        try:
            table=self.parent().current()
            text=[self.name+'  ·  当前输出',preflight.inspect(table).report()]
            locations=[('本地输出',slots.OUTPUT)]
            if self.folder:
                locations.append((slots.target_label(self.folder),slots.checked_folder(self.folder)))
            for title,folder in locations:
                path=slots.local_file(folder/(self.name+'.cube'))
                text.append('\n'+title+'\n'+str(path))
                try:text.append(preflight.compare(table,path) if path.is_file() else '尚未保存')
                except (ValueError,OSError) as error:text.append('读取失败 · '+str(error))
            text.append('\n差异按 sRGB 0～255 级估计，仅对照电脑文件。')
            report_box(self,'槽位对照 · 只读','\n'.join(text))
        except Exception as exc:QMessageBox.warning(self,'检查槽位',str(exc))

    def pick(self,folder,automatic=False):
        self.folder=folder
        self.automatic=automatic
        enabled=not automatic or folder==slots.CURRENT
        self.sync.setEnabled(enabled)
        self.sync.setChecked(enabled)
        self.refresh()

    def browse(self):
        path=QFileDialog.getExistingDirectory(self,'本地卡包目录或其中的 LUTS',str(slots.PRO))
        if path:
            try:self.pick(slots.checked_folder(path))
            except Exception as exc:QMessageBox.warning(self,'检查同步目录',str(exc))

def report_box(parent,title,text,folder=None):
    dialog=QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(610,460)
    layout=QVBoxLayout(dialog)
    body=QPlainTextEdit()
    body.setReadOnly(True)
    body.setPlainText(text)
    layout.addWidget(body)
    if folder:
        def show_folder():
            try:os.startfile(folder)
            except OSError as exc:QMessageBox.warning(dialog,'无法打开目录',str(exc))
        layout.addWidget(button('打开个人包根目录',show_folder,True))
    layout.addWidget(button('关闭',dialog.accept))
    dialog.exec()


class Studio(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GFX Color Studio   /   "+slots.STUDIO_VERSION)
        self.worker=None
        self.custom=None
        self.external=None
        self.restore_kind=None
        self.source=None
        self.slot_name='MyStyle'
        self.sync_path=None  # only an explicit directory selection pins a path
        self.sync_enabled=None
        self.credit=''
        self.tables={}
        self.base=None
        self.image=chart()
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render)
        page=QVBoxLayout(window_body(self,(1160,775),(940,670)))
        page.setContentsMargins(24,18,24,16)
        page.setSpacing(15)
        header=row(page)
        header.addWidget(label('GFX  /  Color Studio','logo'))
        header.addWidget(label('  GFX100S    ·    33³ RGB','dim'))
        self.destination=label(slots.target_label(slots.default_folder()),'dim')
        header.addWidget(self.destination)
        header.addStretch()
        header.addWidget(button('色彩测试图',self.reset_chart))
        if SAMPLE.is_file():
            header.addWidget(button('GFX100S 样片',lambda:self.load_path(str(SAMPLE))))
        header.addWidget(button('打开照片',self.open_photo))
        body=row(page)
        body.setSpacing(20)
        left=QVBoxLayout()
        left.setSpacing(12)
        body.addLayout(left,1)
        self.file=label('参考图   /   色相、肤色与灰阶','dim')
        left.addWidget(self.file)
        self.preview=Compare()
        self.preview.a=qimage(self.image)
        left.addWidget(self.preview,1)
        split=row(left)
        split.addWidget(label('原图'))
        slider=QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0,100)
        slider.setValue(self.preview.split)
        slider.valueChanged.connect(self.split)
        split.addWidget(slider,1)
        split.addWidget(label('调色'))
        self.effect=label('')
        self.effect.setWordWrap(True)
        left.addWidget(self.effect)
        self.note=label('','dim')
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(44)
        left.addWidget(self.note)
        lr=row(left)
        chart_button=QPushButton('Lightroom 色卡')
        menu=QMenu(chart_button)
        menu.addAction('1    导出中性色卡 TIFF…',self.export_chart)
        menu.addAction('2    导入 Lightroom 调色结果…',self.import_chart)
        chart_button.setMenu(menu)
        lr.addWidget(chart_button)
        self.details=button('效果预检…',self.show_report)
        lr.addWidget(self.details)
        lr.addWidget(button('六槽胶卷库…',self.roll_library,True))
        lr.addStretch()
        lr.addWidget(button('恢复备份…',self.restore))
        panel=QFrame()
        panel.setObjectName('panel')
        panel.setFixedWidth(322)
        body.addWidget(panel)
        tools=QVBoxLayout(panel)
        tools.setContentsMargins(17,15,17,16)
        tools.setSpacing(6)
        tools.addWidget(label('胶片预设   /   LUTS','dim'))
        self.combo=QComboBox()
        self.combo.addItems(L.LABELS)
        self.combo.setCurrentIndex(2)
        tools.addWidget(self.combo)
        io=row(tools)
        io.addWidget(button('导入 CUBE / XMP',self.import_look))
        io.addWidget(button('从照片学习',self.learn))
        self.params={}
        for key,title,lo,hi,default in [('mix','效果浓度  %',0,100,100),('red','白平衡  R',-9,9,0),
                ('blue','白平衡  B',-9,9,0),('color','色彩',-4,4,0),('highlights','高光',-2,4,0),('shadows','阴影',-2,4,0)]:
            line=row(tools)
            line.addWidget(label(title))
            line.addStretch()
            value=label(str(default),'value')
            line.addWidget(value)
            s=QSlider(Qt.Orientation.Horizontal)
            s.setRange(lo,hi)
            s.setValue(default)
            s.valueChanged.connect(lambda v,l=value:(l.setText(str(v)),self.timer.start(110)))
            tools.addWidget(s)
            self.params[key]=(s,default)
        self.xp4=QCheckBox('模拟机内 16³ 色表采样')
        self.xp4.setChecked(True)
        self.xp4.toggled.connect(lambda: self.timer.start(50))
        tools.addWidget(self.xp4)
        self.halo=QCheckBox('红色卤化模拟 · 仅电脑预览')
        self.halo.toggled.connect(lambda: self.timer.start(50))
        tools.addWidget(self.halo)
        tools.addStretch()
        actions=row(tools)
        actions.addWidget(button('重置参数',self.reset))
        actions.addWidget(button('另存为…',self.save_as))
        tools.addWidget(button('保存到六槽…',self.save_slot,True))
        footer=row(page)
        footer.addWidget(label('Film simulations from GlassMeter by Glass Works (glass-works.ai)   ·   Emulsion   ·   sLUTy   ·   FujiLUT','dim'))
        footer.addStretch()
        footer.addWidget(button('原预设',lambda:os.startfile(L.BANK)))
        footer.addWidget(button('单表输出',self.open_output))
        self.combo.currentIndexChanged.connect(self.select)
        self.select()
        self.roll_selection=None

    def roll_library(self):
        from roll_ui import RollDialog
        try:
            dialog=RollDialog(self)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:self.fail(str(exc))

    def split(self,v):
        self.preview.split=v
        self.preview.update()

    def reset_chart(self):
        self.display(chart(),'参考图   /   色相、肤色与灰阶')

    def display(self,img,title):
        self.image=img
        self.file.setText(title if len(title)<=76 else '…'+title[-70:])
        self.preview.a=qimage(img)
        self.render()

    def reset(self):
        for s,default in self.params.values():s.setValue(default)
        self.halo.setChecked(False)
        self.timer.stop()
        self.render()

    def fail(self,msg):
        self.note.setText('操作未完成，请查看错误提示。')
        warning=QMessageBox(self)
        warning.setWindowTitle('操作未完成')
        warning.setTextFormat(Qt.TextFormat.PlainText)
        warning.setText(msg[:620])
        warning.exec()

    def open_output(self):
        try:
            if slots.OUTPUT.is_dir():os.startfile(slots.OUTPUT)
            else:QMessageBox.information(self,'本地输出','第一次保存到六槽后将在这里显示输出文件。')
        except OSError as exc:self.fail(str(exc))

    def select(self):
        i=self.combo.currentIndex()
        self.source=None
        try:
            if i==6:
                table,self.credit,self.source,report=self.external
            else:
                name=L.NAMES[i]
                path=L.BANK/(name+'.cube')
                if i==5 or name not in self.tables:
                    self.tables[name]=L.read_cube(path)
                table=self.tables[name]
                with path.open(encoding='utf-8-sig') as stream:
                    self.credit=stream.readline().strip().lstrip('# ')[:170]
                if i==5 and self.credit.startswith('Identity'):
                    self.credit='Identity'
            self.base=table
            self.reset()
            self.note.setText('当前为原预设。查看本地输出与卡包内实际颜色，请用「保存到六槽 → 对照已有表」。')
            if i==6:self.note.setText(report.splitlines()[0])
        except Exception as exc:
            self.base=None
            self.effect.setText('预览不可用')
            self.preview.b=None
            self.preview.update()
            self.fail(str(exc))

    def current(self):
        if self.base is None:raise ValueError('请先打开有效的 LUT。')
        return L.adjust(self.base,**{k:s.value() for k,(s,_) in self.params.items()})

    def render(self):
        if self.base is None:return
        table=self.current()
        self.effect.setText(preflight.inspect(table).status+
                            ('  ·  浓度为 0' if not self.params['mix'][0].value() else ''))
        out=L.apply(table,self.image,xp4=self.xp4.isChecked())
        if self.halo.isChecked():out=L.halation(out)
        self.preview.b=qimage(out)
        self.preview.update()

    def background(self,fn,success,message):
        self.setEnabled(False)
        self.note.setText(message)
        self.worker=Task(fn,self)
        self.on_success=success
        self.worker.done.connect(self.deliver)
        self.worker.failed.connect(self.fail)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    @Slot(object)
    def deliver(self,result):
        try:self.on_success(result)
        except Exception as exc:self.fail(str(exc))

    def finished(self):
        self.setEnabled(True)
        self.on_success=None
        self.worker.deleteLater()
        self.worker=None

    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():
            event.ignore()
            return
        super().closeEvent(event)

    def open_photo(self):
        path=QFileDialog.getOpenFileName(self,'打开 sRGB 照片或 RAF', '', PHOTO)[0]
        self.load_path(path)

    def load_path(self,path):
        if path:
            def loaded(img):
                self.display(img,'GFX100S   /   16-bit RAF    ·    raw.pixls.us #4495    ·    CC0' if Path(path)==SAMPLE else Path(path).name)
                self.note.setText('已载入本地预览。原始相片不会被修改。')
            self.background(lambda:L.read_photo(path,1050),loaded,'正在解码照片…')

    def set_external(self,table,title,credit,source=None,report='照片学习 · sRGB 33³'):
        self.restore_kind=None
        self.external=table,credit,source,report
        title=title if len(title)<=20 else title[:17]+'…'
        if self.combo.count()==6:self.combo.addItem(title)
        self.combo.setItemText(6,title)
        self.combo.setItemData(6,str(source or title),Qt.ItemDataRole.ToolTipRole)
        if self.combo.currentIndex()==6:self.select()
        else:self.combo.setCurrentIndex(6)

    def show_report(self):
        try:
            table=self.current()
            info=preflight.inspect(table)
            photo=preflight.photo(table,self.image)
            text=[self.combo.currentText()+'  ·  浓度 '+str(self.params['mix'][0].value())+'%',
                  info.report(),photo.describe('当前预览图 · 16³')]
            if photo.peak<=1 and info.camera.peak>1:
                text.append('当前画面变化很小，请换用色彩测试图或带有相关色彩的照片。')
            text+=['','按 sRGB 0～255 级与原色比较。峰值取最大通道差，平均值按全部通道计算。'
                   '占比按至少一个通道达到 2 级的节点或像素计算。','16³ 模拟网格与 12 位量化，排除卤化。'
                   '预检无法判断机身是否成功加载、是否启用 3D 或使用降维近似。']
            if self.combo.currentIndex()==6:
                text+=['','来源与兼容性',str(self.source or '照片学习'),self.external[3]]
            else:
                text+=['','当前来源为原预设，并非同步后的槽位。请用「保存到六槽 → 对照已有表」。']
            report_box(self,'效果预检 · 当前参数与原色对照','\n'.join(text))
        except Exception as exc:self.fail(str(exc))

    def examine(self,path,read,restore_name=None):
        def loaded(result):
            title='仅预览可转换部分 · 确定后继续' if result.partial else '导入兼容性 · 确定后预览'
            if confirm(self,title,path.name+'\n\n'+result.report+'\n\n'+preflight.inspect(result.table).status):
                prefix='部分近似 · ' if result.partial else '导入 · '
                self.set_external(result.table,prefix+path.stem,result.credit,path,result.report)
                if restore_name in L.NAMES:
                    self.slot_name=restore_name
                    self.restore_kind='sync' if path.name.startswith('sync-') else 'local'
                    self.note.setText('仅预览备份。使用「保存到六槽」重新勾选恢复目标，核对 '+restore_name+' 的路径。')
            else:
                self.note.setText('已取消导入，保留当前预览。')
        self.background(read,loaded,'正在检查并转换到 sRGB 33³…')

    def import_look(self):
        value=QFileDialog.getOpenFileName(self,'导入外部调色','','调色文件 (*.cube *.CUBE *.xmp *.XMP);;全部文件 (*)')[0]
        if not value:return
        path=Path(value)
        space='sRGB'
        if path.suffix.lower()=='.cube':
            space,ok=QInputDialog.getItem(self,'确认 CUBE 色彩空间',
                '输入和输出必须同空间。按文件来源选择，无法从扩展名判断。\n'
                'Log、HDR、P3、Adobe RGB 或跨空间 LUT 请先转换为 sRGB。',imports.SPACES,0,False)
            if not ok:return
        self.examine(path,lambda:imports.load(path,space))

    def restore(self):
        if not slots.HISTORY.is_dir():
            QMessageBox.information(self,'恢复备份','六槽保存覆盖旧表时会在本地保留备份。')
            return
        value=QFileDialog.getOpenFileName(self,'选择 local 或 sync 备份预览，再保存到目标槽位',
                                          str(slots.HISTORY),'3D LUT (*.cube)')[0]
        if value:self.examine(Path(value),lambda:imports.load(value),Path(value).stem.partition('-')[2])

    def export_chart(self):
        value=QFileDialog.getSaveFileName(self,'导出中性色卡',str(slots.PRO/'import'/'GFX33.tif'),'TIFF (*.tif *.tiff)')[0]
        if value:
            try:
                lightroom_chart.write(slots.export_path(value))
                QMessageBox.information(self,'Lightroom 色卡',
                    '将中性色卡导入 Lightroom 并应用全局调色。关闭裁切、自动、蒙版、镜头校正、颗粒、暗角和锐化。'
                    '\n另存原尺寸 792 × 792、16 位 sRGB TIFF，嵌入 ICC，不加水印。再用「Lightroom 色卡」导入调色结果。')
            except Exception as exc:self.fail(str(exc))

    def import_chart(self):
        value=QFileDialog.getOpenFileName(self,'导入调色后的原尺寸 16 位 sRGB TIFF','','TIFF (*.tif *.tiff)')[0]
        if value:self.examine(Path(value),lambda:lightroom_chart.read(value))

    def learn(self):
        src=QFileDialog.getOpenFileName(self,'第 1 步 · 同一 RAF 未调色的 sRGB 导出，或 RAF 本身','',PHOTO)[0]
        if not src:return
        dst=QFileDialog.getOpenFileName(self,'第 2 步 · 同角度、同裁切的调色后 sRGB 导出',str(Path(src).parent),'导出照片 (*.tif *.tiff *.jpg *.jpeg *.png)')[0]
        if not dst:return
        def compute():
            lut,n=L.learn([(src,dst)])
            return lut,n,L.read_photo(src,1050)
        def learned(result):
            lut,n,img=result
            self.set_external(lut,'学习结果 · 待保存','Learned by sLUTy - sRGB')
            self.display(img,Path(src).name)
            self.note.setText(f'已学习 {n:,} 个颜色网格。请用另一张照片检查颜色，再保存到选定槽位。')
        self.background(compute,learned,'正在匹配画面并学习颜色，照片留在本机…')

    def export_credit(self):
        adjusted=any(s.value()!=default for s,default in self.params.values())
        return self.credit+(' Adjusted in GFX Color Studio.' if adjusted else '')

    def save(self,path):
        try:
            path=slots.export_path(path)
            if self.source and path==self.source.resolve():raise ValueError('请选择不同的导出文件名。')
            L.write_cube(path,self.current(),self.export_credit(),backup=True)
            self.note.setText('已保存 '+str(path)+'  ·  卤化仅用于预览。')
        except Exception as exc:self.fail(str(exc))

    def save_as(self):
        path=QFileDialog.getSaveFileName(self,'导出为三维 LUT',str(slots.PRO/'import'/'MyLook.cube'),'3D LUT (*.cube)')[0]
        if path:self.save(Path(path))

    def save_slot(self):
        dialog=SlotDialog(self)
        self.destination.setText(slots.target_label(dialog.folder))
        if not dialog.exec():return
        try:
            name=dialog.name
            sync=dialog.sync.isChecked()
            local=dialog.local.isChecked()
            folder=dialog.folder if sync else None
            automatic=dialog.automatic
            table,credit,source=self.current(),self.export_credit(),self.source
            targets=slots.paths(name,folder,source,local=local,table=table)
            summary='\n'.join(('已有同色表  ' if slots.matches(p,table) else
                              '备份并替换  ' if p.exists() else '新建  ')+str(p) for p in targets)
            version=slots.target_label(folder) if sync else '仅本地输出'
            if not confirm(self,'确认目标槽位',self.combo.currentText()+' → '+name+'\n'+version+
                           '\n'+preflight.inspect(table).status+'\n\n'+summary+
                           '\n\n同色表跳过写入。模拟 16³ 和卤化仅用于预览。'):return
            def complete(result):
                self.slot_name,self.sync_path,self.sync_enabled=name,None if automatic else dialog.folder,sync
                self.destination.setText(slots.target_label(dialog.folder) if sync else '仅本地输出')
                paths,backup=result
                if not paths:
                    self.note.setText('所选位置的颜色已相同，未重复写入或备份。')
                    return
                self.note.setText('已更新 '+name+'.cube · '+version
                                  +('  旧文件已备份。' if backup else ''))
                QMessageBox.information(self,'保存完成','\n'.join(map(str,paths))+
                                        ('\n\n旧表备份\n'+str(backup) if backup else ''))
            self.background(lambda:slots.save(name,table,credit,folder,source,automatic=automatic,
                                               local=local,changes=True),complete,'正在保存并复读目标色表…')
        except Exception as exc:self.fail(str(exc))

def run_ui(window_type=Studio,slot_type=SlotDialog):
    app=QApplication(sys.argv)
    if app.platformName()=='offscreen':
        for name in ('msyh.ttc','msyhbd.ttc','consola.ttf','consolab.ttf'):
            QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/name))
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    win=window_type()
    if '--sample-preview' in sys.argv and SAMPLE.is_file():
        win.display(L.read_photo(SAMPLE,1050),'GFX100S   /   16-bit RAF    ·    raw.pixls.us #4495    ·    CC0')
    win.show()
    if '--layout-check' in sys.argv:
        app.processEvents()
        output=Path(os.environ.get('GFX_LAYOUT_DIR',slots.PRO/'import'))
        output.mkdir(parents=True, exist_ok=True)
        if not win.grab().save(str(output/('sample-preview.png' if '--sample-preview' in sys.argv else 'layout-check.png'))):
            sys.exit(1)
        if '--sample-preview' not in sys.argv:
            dialog = slot_type(win)
            dialog.show()
            app.processEvents()
            if not dialog.grab().save(str(output/'slot.png')):
                sys.exit(1)
            if window_type is Studio:
                from roll_ui import RollDialog
                rolls=RollDialog(win)
                rolls.show()
                app.processEvents()
                if not rolls.grab().save(str(output/'rolls.png')):
                    sys.exit(1)
    else:
        sys.exit(app.exec())


if __name__=='__main__':
    run_ui()

