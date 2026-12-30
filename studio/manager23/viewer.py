"""Colour comparison, loupe and per-channel histogram."""
from ui import *
import numpy as np


class Photo(QWidget):
    dropped=Signal(str)
    zoomed=Signal(float)
    def __init__(self,hint="照片预览",accept=False):
        super().__init__()
        self.src=None
        self.out=None
        self.hint=hint
        self.view=1  # 0 source, 1 render, 2 compare
        self.split=.50
        self.zoom=1.
        self.pan=QPointF()
        self.drag=None
        self.names=("原片","效果")
        self.setMinimumSize(140,115)
        self.setAcceptDrops(accept)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setAccessibleName("影像预览。滚轮缩放，拖动平移或分隔线，双击归位。")
        self.alt=False

    def dragEnterEvent(self,e):
        if any(u.isLocalFile() for u in e.mimeData().urls()): e.acceptProposedAction()
    def dropEvent(self,e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.dropped.emit(u.toLocalFile())
                e.acceptProposedAction()
                break

    def show_pair(self,first,second=None,reset=False):
        self.src=pix(first) if first is not None else None
        self.out=pix(second) if second is not None else self.src
        if reset: self.reset()
        self.update()
    def mode(self,k):
        self.view=k
        self.update()
    def reset(self):
        self.zoom=1.
        self.split=.5
        self.pan=QPointF()
        self.zoomed.emit(1.)
        self.update()
    def _area(self):
        return self.rect().toRectF().adjusted(1,1,-1,-1)
    def _ratio(self):
        if not self.src or self.src.isNull():return 1.
        area=self._area()
        return min(area.width()/self.src.width(),area.height()/self.src.height())
    def area(self):
        if not self.src:return self._area()
        area=self._area()
        k=self.zoom*self._ratio()
        w,h=self.src.width()*k,self.src.height()*k
        x=max((w-area.width())/2,0.)
        y=max((h-area.height())/2,0.)
        self.pan.setX(min(x,max(-x,self.pan.x())))
        self.pan.setY(min(y,max(-y,self.pan.y())))
        result=QRectF(0,0,w,h)
        result.moveCenter(area.center()+self.pan)
        return result
    def visible(self):
        return self.area().intersected(self._area())
    def boundary(self):
        v=self.visible()
        return v.left()+self.split*v.width()
    def paintEvent(self,e):
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.setPen(NONE)
            p.setBrush(QColor("#0e1013"))
            p.drawRoundedRect(self._area(),6,6)
            if not self.src or self.src.isNull():
                p.setPen(QColor("#858c95"))
                p.drawText(self._area(),MID|Qt.TextFlag.TextWordWrap,self.hint)
                return
            view=self.visible()
            rect=self.area()
            clip=QPainterPath()
            clip.addRoundedRect(view,5,5)
            p.setClipPath(clip)
            mode=0 if self.alt else self.view
            if mode!=1:
                p.drawPixmap(rect,self.src,QRectF(self.src.rect()))
            if mode==1 or mode==2:
                p.save()
                if mode==2:
                    p.setClipRect(QRectF(self.boundary(),view.y(),view.width(),view.height()),Qt.ClipOperation.IntersectClip)
                p.drawPixmap(rect,self.out,QRectF(self.out.rect()))
                p.restore()
            if mode==2:
                x=self.boundary()
                p.setBrush(QColor(255,255,255,222))
                p.drawRect(QRectF(x-.8,view.top(),1.6,view.height()))
                cy=view.center().y()
                p.setBrush(QColor("#f2f0ea"))
                p.drawEllipse(QPointF(x,cy),15,15)
                p.setPen(QPen(QColor("#25282b"),1.6))
                for side in (-1,1):
                    p.drawPolyline(QPolygonF([QPointF(x+3*side,cy-4),QPointF(x+7*side,cy),
                                              QPointF(x+3*side,cy+4)]))
                for k,tx in enumerate(self.names):
                    width=max(54,p.fontMetrics().horizontalAdvance(tx)+22)
                    if width+24>(x-view.left() if not k else view.right()-x): continue
                    tag=QRectF(view.left()+13 if k==0 else view.right()-width-13,view.top()+13,width,25)
                    p.setBrush(QColor(12,15,20,190))
                    p.setPen(NONE)
                    p.drawRoundedRect(tag,5,5)
                    p.setPen(QColor("#f5f3f0"))
                    p.drawText(tag,MID,tx)
        finally:
            p.end()

    def enlarge(self,mult,point=None):
        if not self.src:return
        old=self.zoom
        self.zoom=max(1.,min(12.,old*mult))
        focus=(point or self._area().center())-self._area().center()
        self.pan=focus-(focus-self.pan)*(self.zoom/old)
        self.zoomed.emit(self.zoom)
        self.update()
    def wheelEvent(self,e):
        self.enlarge(1.17**(e.angleDelta().y()/120),e.position())
        e.accept()
    def mouseDoubleClickEvent(self,e):
        self.reset()
    def mousePressEvent(self,e):
        if e.button()!=Qt.MouseButton.LeftButton or not self.src: return
        if self.view==2 and abs(self.boundary()-e.position().x())<22:
            self.drag=("split",None)
        elif self.zoom>1:
            self.drag=("pan",e.position()-self.pan)
        else:
            self.alt=True
            self.update()
    def mouseReleaseEvent(self,e):
        self.drag=None
        self.alt=False
        self.update()
    def mouseMoveEvent(self,e):
        if self.drag:
            if self.drag[0]=="split":
                v=self.visible()
                self.split=max(.015,min(.985,(e.position().x()-v.x())/max(1,v.width())))
            else:
                self.pan=e.position()-self.drag[1]
            self.update()
        self.setCursor(Qt.CursorShape.SplitHCursor if self.view==2 and abs(self.boundary()-e.position().x())<20
                      else Qt.CursorShape.OpenHandCursor if self.zoom>1 else Qt.CursorShape.ArrowCursor)


class Histogram(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(86)
        self.setMinimumWidth(135)
        self.values=None
        self.setAccessibleName("拍摄效果 RGB 直方图")
    def show_hist(self,img):
        hist=np.asarray(img.histogram(),np.float32).reshape((3,256))
        hist=np.pad(hist,((0,0),(1,1)),mode="edge")
        hist=np.sqrt((hist[:,:-2]+2*hist[:,1:-1]+hist[:,2:])/4)
        self.values=np.clip(hist/max(1,float(np.percentile(hist,99.7))),0,1)
        self.update()
    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(self.rect()).adjusted(2,2,-2,-7)
        p.setPen(NONE)
        p.setBrush(QColor("#15171b"))
        p.drawRoundedRect(r,5,5)
        p.setPen(QPen(QColor("#303339"),1))
        for i in range(1,4):
            x=r.width()*i/4+r.x()
            p.drawLine(QPointF(x,r.y()+3),QPointF(x,r.bottom()))
        if self.values is not None:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            for data,col in zip(self.values,("#ee6056","#62d695","#6085f3")):
                q=QPainterPath()
                q.moveTo(r.bottomLeft())
                for i,y in enumerate(data):
                    q.lineTo(r.x()+i/255*r.width(),r.bottom()-float(y)*r.height()*.94)
                q.lineTo(r.bottomRight())
                q.closeSubpath()
                c=QColor(col)
                c.setAlpha(135)
                p.setPen(QPen(c,.8))
                c.setAlpha(99)
                p.setBrush(c)
                p.drawPath(q)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        for i in range(128):
            p.setPen(QPen(QColor(i*2,i*2,i*2),2))
            p.drawLine(QPointF(r.left()+i*r.width()/128,r.bottom()+4),QPointF(r.left()+(i+1)*r.width()/128,r.bottom()+4))
        p.end()


class ZoomBar(QWidget):
    def __init__(self,viewer):
        super().__init__()
        self.info=label("适合","muted",align=MID)
        self.info.setFixedWidth(42)
        viewer.zoomed.connect(lambda z:self.info.setText(f"{round(100*z)}%" if z>1 else "适合"))
        l=layout(self,H,gap=1)
        l.addWidget(btn("",lambda:viewer.enlarge(.8),"minus","plain","缩小"))
        l.addWidget(self.info)
        l.addWidget(btn("",lambda:viewer.enlarge(1.25),"plus","plain","放大"))
        l.addWidget(btn("",viewer.reset,"fit","plain","适合窗口"))
