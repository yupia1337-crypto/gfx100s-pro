"""Shared controls for GFX Camera Studio. GPL-2.0-only."""
from __future__ import annotations
from pathlib import Path
from functools import lru_cache
import math

from PIL import Image
from PySide6.QtCore import Qt,QSize,QPointF,QRectF,Signal,QTimer,QEvent
from PySide6.QtGui import QPainter,QColor,QPixmap,QImage,QPen,QBrush,QIcon,QPainterPath,QFont,QPolygonF
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QLabel,QPushButton,QToolButton,QWidget,QFrame,QVBoxLayout,
    QHBoxLayout,QSizePolicy,QSlider,QComboBox,QScrollArea,QAbstractItemView,QTableWidget,
    QTableWidgetItem,QHeaderView,QFileDialog,QSpinBox,QSplitter,QStyle,QAbstractSpinBox,
    QLineEdit,QDateEdit,QCheckBox,QRadioButton,QProgressBar,QButtonGroup,QMessageBox,
    QMenu,QDialog,QDialogButtonBox,QGridLayout,QStackedWidget,QLayout,QStyleOption)

H=Qt.Orientation.Horizontal
V=Qt.Orientation.Vertical
MID=Qt.AlignmentFlag.AlignCenter
LEFT=Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter
RIGHT=Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter
TOP=Qt.AlignmentFlag.AlignTop
ACCENT="#ff8155"
INK="#f3f3f1"
DUST="#abb0b8"
DIM="#878e98"
NONE=Qt.PenStyle.NoPen
PIC_FILTER="照片 (*.jpg *.jpeg *.raf *.tif *.tiff *.png *.webp *.bmp)"
WALL_FILTER="肩屏素材 (*.png *.jpeg *.jpg *.webp *.bmp *.gif *.apng *.tif *.tiff *.bin)"
PATHS={
"lab":'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M12 4v16M5 16l4-5 3 3m1 2 3-4 3 4"/><circle cx="16.5" cy="8.5" r=".9"/>',
"lut":'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4m-4 6h4M17 9h4m-4 6h4M7 12h10"/>',
"wall":'<rect x="2.5" y="5" width="19" height="14" rx="3"/><circle cx="9" cy="12" r="3.5"/><path d="M9 12l1-2m4-1h4m-4 3h4m-4 3h2"/>',
"media":'<rect x="6" y="3" width="15" height="15" rx="2"/><path d="M17 21H5a2 2 0 0 1-2-2V7m3 8 5-5 4 4 2-2 4 4"/><circle cx="16" cy="7.5" r="1"/>',
"usb":'<path d="M4 7h4l2-3h5l2 3h3a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z"/><circle cx="12" cy="13" r="4"/>',
"logs":'<path d="M6 3h8l4 4v4M6 3a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-1M14 3v5h4M8 8h2M8 15h3l2-4 3 6 2-3h4"/>',
"boot":'<path d="M5 8l5-5h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V9Z M11 6v3m3-3v3m3-3v3M8 16h8"/>',
"folder":'<path d="M2 17V6a2 2 0 0 1 2-2h5l2 3h8a2 2 0 0 1 2 2v2M3 19l2-8h17l-2 8a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/>',
"export":'<path d="M5 15v4a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-4M12 16V3m-5 5 5-5 5 5"/>',
"import":'<path d="M5 15v4a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-4M12 3v13m-5-5 5 5 5-5"/>',
"save":'<path d="M4 3h12l5 5v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1ZM8 3v6h8V4m-9 17v-8h10v8"/>',
"reset":'<path d="M3 11a9 9 0 1 1 3 8M3 5v6h6"/>',
"split":'<path d="M12 2v20m-3-17H4a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h5M15 5h5a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1h-5"/>',
"plus":'<path d="M5 12h14m-7-7v14"/>',
"minus":'<path d="M5 12h14"/>',
"fit":'<path d="M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5"/>',
"eye":'<path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3"/>',
"star":'<path d="M12 3l3 6 6.5 1-4.7 4.6 1.1 6.4-5.9-3-5.9 3 1.1-6.4L2.5 10 9 9Z"/>',
"swap":'<path d="M4 8h16l-4-4m4 12H4l4 4"/>',
"next":'<path d="m9 6 6 6-6 6"/>',
"back":'<path d="m15 6-6 6 6 6"/>',
"info":'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.5"/>',
"play":'<path d="M7 4v16l13-8Z"/>',
"stop":'<rect x="5" y="5" width="14" height="14" rx="1"/>',
"check":'<path d="m4 12 5 5L20 6"/>',
"sun":'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
"settings":'<path d="M3 5h3m5 0h10M3 12h10m5 0h3M3 19h5m5 0h8"/><circle cx="8" cy="5" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="10" cy="19" r="2"/>',
"film":'<circle cx="9" cy="10" r="6"/><circle cx="15" cy="10" r="6"/><circle cx="12" cy="15" r="6"/>',
"clock":'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
}


@lru_cache(maxsize=150)
def icon(name,color=INK,size=20):
    pm=QPixmap(size*2,size*2)
    pm.fill(Qt.GlobalColor.transparent)
    painter=QPainter(pm)
    svg=QSvgRenderer((f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7">'+PATHS[name]+'</svg>').encode())
    svg.render(painter)
    painter.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def brand(size=40):
    pm=QPixmap(size*2,size*2)
    pm.fill(Qt.GlobalColor.transparent)
    p=QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size/24,size/24)
    p.setPen(NONE)
    p.setBrush(QColor("#ff8051"))
    p.drawRoundedRect(QRectF(0,0,48,48),11,11)
    p.translate(24,24)
    p.setBrush(QColor("#181818"))
    for _ in range(6):
        p.rotate(60)
        p.drawPolygon(QPolygonF([QPointF(-17,-6.6),QPointF(-3,-17.8),QPointF(7,-8.5),QPointF(-6,-8.5)]))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def theme():
    return r"""
* { font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; color:#edf0f3; }
QMainWindow,QDialog,QWidget#body {background:#15171a;}
QWidget:disabled { color: #747b85; }
QFrame#sidebar {background:#111316;border-right:1px solid #272a2e;}
QFrame#box {background:#202328;border:1px solid #2d3137;border-radius:10px;}
QFrame#well {background:#101214;border:1px solid #2c3034;border-radius:9px;}
QFrame#notice {background:#262522;border:1px solid #49392d;border-radius:8px;}
QFrame#status {background:#191b1f;border-top:1px solid #2b2d31;}
QFrame#rule {background:#34383e; max-height:1px; min-height:1px; border:0;}
QFrame#vRule {background:#34383e; max-width:1px; min-width:1px; border:0;}
QLabel,QCheckBox,QRadioButton {background:transparent;}
QLabel#title {font-size:22px;font-weight:650;letter-spacing:0.5px;}
QLabel#brand {font-family:"Segoe UI";font-size:20px;font-weight:800;letter-spacing:1px;color:#fff;}
QLabel#tag {font-family:"Segoe UI";font-size:10px;font-weight:600;letter-spacing:1.4px;color:#9299a3;}
QLabel#h {font-size:14px;font-weight:650;}
QLabel#strong {font-size:13px;font-weight:600;color:#ffffff;}
QLabel#number {font-size:21px;font-family:"Segoe UI";font-weight:600;}
QLabel#muted {font-size:12px;color:#aab1bb;}
QLabel#footer {font-size:12px;color:#adb3bc;}
QLabel#sub {font-size:12px;color:#89919e;}
QLabel#section {font-size:11px;color:#858c98;font-weight:500;letter-spacing:1px;}
QLabel#small {font-size:11px;color:#aab1bb;}
QLabel#accent {font-size:12px;color:#ff9873;font-weight:600;}
QLabel#token {font-family:"Consolas";font-size:13px;color:#ffd2bc;}
QLabel#pill {font-size:11px;color:#ff9f7a;background:#3c2c26;padding:4px 9px;border-radius:5px;}
QLabel#hint {font-size:12px;color:#f5bf94;}
QLabel#ok {font-size:12px;color:#84dec2;}
QToolTip {background:#353a41;color:white;padding:6px;border:1px solid #464c55;}
QPushButton {background:#2d3137;border:1px solid #3a4048;font-size:13px;border-radius:6px;min-height:22px;padding:5px 12px;font-weight:500;}
QPushButton:hover {background:#383e47;border-color:#575e69;}
QPushButton:pressed {background:#25292f;}
QPushButton:disabled {background:#24272c;border-color:#30343a;color:#767f89;}
QPushButton#primary {background:#ff8051;border:1px solid #ff8051;color:#241812;font-weight:650;}
QPushButton#primary:hover {background:#ff986f;border-color:#ff986f;}
QPushButton#primary:pressed {background:#ee6b43;}
QPushButton#primary:disabled {background:#55423a;border-color:#55423a;color:#a99891;}
QPushButton#plain {background:transparent;border:1px solid transparent;color:#bfc5cf;padding:3px 7px;}
QPushButton#plain:hover {background:#30343a;color:#fff;}
QPushButton#plain:checked {background:#41312a;color:#ff9e7c;border:1px solid #714833;}
QPushButton#plain:disabled {color:#777e85;}
QPushButton#nav {padding:9px 14px;text-align:left;border:0;background:transparent;font-size:14px;color:#b9bfc8;border-radius:7px;}
QPushButton#nav:hover {background:#22262b;color:#fff;}
QPushButton#nav:checked {background:#392922;color:#ff9267;font-weight:650;}
QPushButton#seg {background:#181b1f;color:#afb5bf;border-radius:5px;padding:3px 6px;min-height:22px;border:1px solid #30343a;font-size:12px;}
QPushButton#seg:hover {background:#2b3036;color:white;}
QPushButton#seg:checked {background:#463029;color:#ffa381;border:1px solid #83513c;font-weight:600;}
QPushButton#slot {background:#181b1e;border:1px solid #3c4349;padding:4px;min-height:35px;}
QPushButton#slot:checked {border:2px solid #ff8255;background:#3d2c25;}
QLineEdit,QAbstractSpinBox,QComboBox {background:#16191d;min-height:24px;border:1px solid #393e46;border-radius:5px;padding:4px 9px;selection-background-color:#964b34;}
QComboBox {padding-right:24px;}
QComboBox:hover,QLineEdit:focus,QComboBox:focus,QAbstractSpinBox:focus {border-color:#757c85;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:right center;width:22px;border:0;}
QComboBox::down-arrow {image:url(__CHEVRON__);width:13px;height:13px;}
QComboBox QAbstractItemView,QMenu {background:#25292f;color:#e9e9e9;border:1px solid #464b54;padding:5px;outline:0;selection-background-color:#5d3b31;selection-color:#fff;}
QMenu::item,QComboBox QAbstractItemView::item {min-height:25px;padding:4px 12px;border-radius:3px;}
QMenu::item:selected,QComboBox QAbstractItemView::item:selected {background:#56392f;color:#ffb08d;}
QMenu::separator {height:1px;background:#393e44;margin:4px 0;}
QSlider::groove:horizontal {height:4px;background:#42474e;border-radius:2px;}
QSlider::sub-page:horizontal {background:#ed835d;border-radius:2px;}
QSlider::handle:horizontal {background:#f4f5f6;border:1px solid #191b1e;width:12px;margin:-5px 0;border-radius:7px;}
QSlider::handle:horizontal:hover {background:#ffb998;}
QSlider::handle:horizontal:disabled,QSlider::sub-page:horizontal:disabled {background:#5a6067;}
QCheckBox,QRadioButton {spacing:7px;min-height:24px;font-size:12px;}
QCheckBox::indicator,QRadioButton::indicator {width:15px;height:15px;border:1px solid #575d66;background:#17191d;border-radius:4px;}
QRadioButton::indicator {border-radius:8px;}
QCheckBox::indicator:checked,QRadioButton::indicator:checked {background:#ff895e;border:1px solid #ff895e; image:url(__CHECK__);}
QScrollArea {border:0;background:transparent;}
QScrollArea>QWidget>QWidget {background:transparent;}
QScrollBar:vertical {background:transparent;width:8px;margin:0 1px;}
QScrollBar:horizontal {background:transparent;height:9px;margin:1px 0;}
QScrollBar::handle {background:#484e57;border-radius:3px;min-height:28px;min-width:28px;}
QScrollBar::handle:hover {background:#676e79;}
QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0;}
QScrollBar::add-page,QScrollBar::sub-page {background:transparent;}
QHeaderView {background:#202329;}
QHeaderView::section {background:#252930;border:0;border-bottom:1px solid #363b43;padding:9px 8px;font-size:11px;font-weight:600;color:#b3bac4;}
QTableView {background:#1c1f24;alternate-background-color:#1f2227;border:1px solid #2e3238;border-radius:7px;outline:0;gridline-color:#2b3037;selection-background-color:#4a342b;selection-color:white;color:#e2e5eb;font-size:12px;}
QTableView::item {border:0;padding:4px 7px;}
QTableView::item:hover {background:#30353d;}
QTableView::item:selected {color:white;background:#50372e;}
QAbstractScrollArea::corner {background:#202328;}
QSplitter::handle {background:transparent;}
QProgressBar {background:#30343b;height:5px;border-radius:2px;border:0;}
QProgressBar::chunk {background:#ff8558;border-radius:2px;}
QMessageBox {background:#1d2024;}
""".replace("__CHEVRON__",(Path(__file__).parent/"chevron.svg").as_posix()).replace("__CHECK__",(Path(__file__).parent/"tick.svg").as_posix())


def pix(image):
    if isinstance(image,QPixmap):return image
    if image.mode!="RGB":image=image.convert("RGB")
    return QPixmap.fromImage(QImage(image.tobytes("raw","RGB"),image.width,image.height,
                                    3*image.width,QImage.Format.Format_RGB888).copy())


def label(text="",kind="",wrap=False,align=None):
    v=QLabel(str(text))
    if kind: v.setObjectName(kind)
    v.setWordWrap(wrap)
    v.setTextFormat(Qt.TextFormat.PlainText)
    if align: v.setAlignment(align)
    return v


def squeeze(v):
    v.setMinimumWidth(0)
    v.setSizePolicy(QSizePolicy.Policy.Ignored,v.sizePolicy().verticalPolicy())
    return v


class Elide(QLabel):
    """Bound long path and file captions to the available line width."""
    def __init__(self,text="",kind="muted"):
        super().__init__()
        self.setObjectName(kind)
        self.setTextFormat(Qt.TextFormat.PlainText)
        squeeze(self)
        self.setText(text)
    def setText(self,text):
        self.full=str(text)
        self.setToolTip(self.full)
        super().setText(self.fontMetrics().elidedText(self.full,Qt.TextElideMode.ElideMiddle,max(18,self.width()-3)))
    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.setText(self.full)


def btn(text,slot=None,ic=None,kind="",tip=None):
    b=QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if kind: b.setObjectName(kind)
    if ic:
        b.setIcon(icon(ic,"#251811" if kind=="primary" else "#dce0e4",18))
        b.setIconSize(QSize(16,16))
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if slot is not None: b.clicked.connect(slot)
    return b


def layout(w,direction=V,m=0,gap=10):
    l=QVBoxLayout(w) if direction==V else QHBoxLayout(w)
    l.setContentsMargins(*((m,)*4 if isinstance(m,int) else m))
    l.setSpacing(gap)
    return l


def row(*items,gap=8):
    l=QHBoxLayout()
    l.setContentsMargins(0,0,0,0)
    l.setSpacing(gap)
    for w in items:
        n=0
        if isinstance(w,tuple):w,n=w
        if w is None:l.addStretch(1)
        elif isinstance(w,QLayout):l.addLayout(w,n)
        elif isinstance(w,int): l.addSpacing(w)
        else:l.addWidget(w,n)
    return l


def box(m=15,gap=10,name="box",orient=V):
    w=QFrame()
    w.setObjectName(name)
    return w,layout(w,orient,m,gap)


def rule(vertical=False):
    r=QFrame()
    r.setObjectName("vRule" if vertical else "rule")
    return r


def scroll(content,minw=0):
    sc=QScrollArea()
    sc.setWidgetResizable(True)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    sc.setWidget(content)
    if minw: sc.setMinimumWidth(minw)
    return sc


class Combo(QComboBox):
    def __init__(self,values=(),index=0):
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(3)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.addItems(values)
        self.setCurrentIndex(index)
        self.setMaxVisibleItems(15)
    def wheelEvent(self,event):
        # A scroll through a tall controls column must not silently edit the photo.
        if self.view().isVisible():
            return super().wheelEvent(event)
        event.ignore()


class Segments(QWidget):
    changed=Signal(int)
    def __init__(self,values,index=0):
        super().__init__()
        self.boxes=[]
        self.group=QButtonGroup(self)
        self.group.setExclusive(True)
        lay=layout(self,H,gap=4)
        for i,name in enumerate(values):
            b=btn(name,kind="seg")
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            b.setMinimumWidth(25)
            self.group.addButton(b,i)
            lay.addWidget(b,1)
            self.boxes.append(b)
        self.set(index)
        self.group.idClicked.connect(self.changed)
    def index(self):return self.group.checkedId()
    def set(self,v):self.boxes[v].setChecked(True)


class Slider(QSlider):
    def wheelEvent(self,e):e.ignore()


class Range(QWidget):
    changed=Signal(int)
    def __init__(self,title,lo,hi,default,unit="",step=1,sign=False):
        super().__init__()
        self.lo,self.step,self.unit,self.sign=lo,step,unit,sign
        self.text=label(title)
        self.current=label("","token",align=RIGHT)
        self.bar=Slider(H)
        self.bar.setAccessibleName(title)
        self.bar.setRange(0,(hi-lo)//step)
        self.bar.setPageStep(max(1,(hi-lo)//step//10))
        self.bar.setFixedHeight(18)
        self.bar.valueChanged.connect(self.update_label)
        l=layout(self,gap=3)
        l.addLayout(row(self.text,None,self.current))
        l.addWidget(self.bar)
        self.set(default)
    def set(self,v):
        self.bar.setValue(round((v-self.lo)/self.step))
        self.update_label()
    def value(self):return self.lo+self.bar.value()*self.step
    def update_label(self,*_):
        v=self.value()
        self.current.setText(("+" if self.sign and v>0 else "")+str(v)+self.unit)
        self.changed.emit(v)


def table(headers,widths=None,multi=False):
    w=QTableWidget(0,len(headers))
    w.setHorizontalHeaderLabels(headers)
    w.setWordWrap(False)
    w.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    w.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if multi else QAbstractItemView.SelectionMode.SingleSelection)
    w.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    w.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    w.setShowGrid(False)
    w.setAlternatingRowColors(True)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(36)
    header=w.horizontalHeader()
    header.setDefaultAlignment(LEFT)
    header.setHighlightSections(False)
    for i,k in enumerate(widths or [0]*len(headers)):
        if k:w.setColumnWidth(i,k)
        else:header.setSectionResizeMode(i,QHeaderView.ResizeMode.Stretch)
    w.setMinimumWidth(140)
    w.setMinimumHeight(100)
    return w


def fill(table,rows):
    blocked=table.blockSignals(True)
    table.setUpdatesEnabled(False)
    try:
        table.clearContents()
        table.setRowCount(len(rows))
        for i,values in enumerate(rows):
            for col,value in enumerate(values):
                if isinstance(value,QTableWidgetItem):it=value
                else:
                    text="—" if value is None or value=="" else str(value)
                    it=QTableWidgetItem(text)
                    it.setToolTip(text)
                table.setItem(i,col,it)
    finally:
        table.setUpdatesEnabled(True)
        table.blockSignals(blocked)


def chosen(table):
    return sorted(i.row() for i in table.selectionModel().selectedRows() if not table.isRowHidden(i.row()))


def confirm(parent,title,message,button="确定"):
    dlg=QMessageBox(parent)
    dlg.setWindowTitle(title)
    dlg.setTextFormat(Qt.TextFormat.PlainText)
    dlg.setText(message)
    okay=dlg.addButton(button,QMessageBox.ButtonRole.AcceptRole)
    cancel=dlg.addButton("取消",QMessageBox.ButtonRole.RejectRole)
    dlg.setDefaultButton(cancel)
    dlg.exec()
    return dlg.clickedButton() is okay


def open_folder(parent,title):
    return QFileDialog.getExistingDirectory(parent,title,"",QFileDialog.Option.ShowDirsOnly |
        QFileDialog.Option.DontResolveSymlinks)


def size_str(n):
    if n is None:return "—"
    for unit in ("B","KB","MB","GB","TB"):
        if n<1024:return f"{n:,.1f} {unit}" if n%1 else f"{int(n):,} {unit}"
        n/=1024
    return f"{n:.1f} PB"


class Page(QWidget):
    def __init__(self,app,title,tag,buttons=()):
        super().__init__()
        self.main=app
        self.lib=app.lib
        self.shell=layout(self,m=(22,18,22,16),gap=14)
        self.head=label(title,"title")
        self.tag=label(tag,"pill")
        self.actions=row(self.head,3,self.tag,None,*buttons)
        self.shell.addLayout(self.actions)
        self.content=QHBoxLayout()
        self.content.setSpacing(16)
        self.shell.addLayout(self.content,1)
    def activate(self):
        pass

    def run(self,*args,**kwargs):return self.main.run(*args,**kwargs)
    def say(self,*args):self.main.say(*args)
    def fail(self,err):self.main.error(err)
