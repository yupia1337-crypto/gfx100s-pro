"""Deterministic neutral highlight target for in-camera tests, no hardware control."""
from PIL import Image,ImageDraw
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QDialog
from ui import pix


def pattern():
    """1920 x 1440, 12 isolated neutral lamps, midgray registration and colour controls."""
    im=Image.new("RGB",(1920,1440),(21,21,21))
    p=ImageDraw.Draw(im)
    for col,x in enumerate((273,731,1189,1647)):
        for row,y in enumerate((283,720,1157)):
            r=(12,17,21,25)[col]
            c=(255,246,226)[row]
            p.ellipse((x-r,y-r,x+r,y+r),fill=(c,c,c))
    # Keep the side references below the detection threshold. Step wedge at
    # both edges reveals a clipped black point, shadows and obvious exposure drift.
    for i,c in enumerate((5,22,32,49,72,104,133,172)):
        for x in (37,1833):
            p.rectangle((x,438+i*72,x+50,438+i*72+57),fill=(c,c,c))
    for j,x in enumerate((190,426,662,898,1134,1370,1606)):
        c=((133,51,39),(107,82,51),(44,106,51),(105,105,105),(40,104,127),(48,65,135),(118,48,96))[j]
        p.rectangle((x,1317,x+123,1364),fill=c)
        p.rectangle((x,76,x+123,123),fill=(42+j*19,)*3)
    for x,y in ((43,48),(1877,48),(43,1392),(1877,1392),(960,720)):
        p.line((x-23,y,x+23,y),fill=(140,)*3,width=4)
        p.line((x,y-23,x,y+23),fill=(140,)*3,width=4)
    p.ellipse((921,681,999,759),outline=(97,)*3,width=3)
    return im


class Target(QDialog):
    def __init__(self,owner):
        super().__init__(owner,Qt.WindowType.Dialog|Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("GFX · 光效测试图   Esc 返回")
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setModal(True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.bg=pix(pattern())

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),Qt.GlobalColor.black)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w=min(self.width(),self.height()*4/3)
        h=w*.75
        p.drawPixmap(QRectF((self.width()-w)*.5,(self.height()-h)*.5,w,h),self.bg,QRectF(self.bg.rect()))
        p.end()

    def mouseReleaseEvent(self,event):
        self.reject()
