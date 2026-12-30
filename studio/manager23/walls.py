"""Exact display order, album slots, loop conversion and dashboard profiles."""
from dataclasses import dataclass
from pathlib import Path
import math
import struct
import os
from datetime import date

from PIL import Image, ImageOps, ImageDraw, ImageFont
import numpy as np

LABELS=("拍摄模式","感光度","对焦模式","胶片编号","滤镜强度","去雾","电量","运行时间")
STILLS=("GFXWALL.BIN",)+tuple(f"GFXW{i:02}.BIN" for i in range(2,7))
FILES=STILLS+("GFXCFG.BIN",)
NAMES=("人像","旧版壁纸","山影","月球轨道","光圈","海面")
MOTION=("静态","0.5 帧 / 秒","1 帧 / 秒","2 帧 / 秒","飘雪","环绕")
PANEL=("仅壁纸","极简参数栏","经典拨盘","自定义 A","自定义 B")
FIELD=Path(__file__).resolve().parents[2]/"gfx-pro/field23"
SOURCE=FIELD/"wallpapers/01/source.png"
BUNDLED=FIELD.parent/"field2301/resources"


@dataclass(frozen=True)
class Framing:
    ratio: float=1.
    x: float=.5
    y: float=.5
    threshold: int=134
    invert: bool=False
    dither: bool=False
    cover: bool=True

    def placement(self,w,h,width=304,height=230):
        if (not 1<=self.ratio<=3.5 or not 0<=self.x<=1 or not 0<=self.y<=1
                or not 1<=self.threshold<=255 or min(w,h)<1):
            raise ValueError("构图位置、阈值或缩放超出范围。")
        scale=max(width/w,height/h)*self.ratio if self.cover else min(width/w,height/h)
        a,b=max(1,int(w*scale+.5)),max(1,int(h*scale+.5))
        if self.cover:
            return -int((a-width)*self.x+.5),-int((b-height)*self.y+.5),a,b
        return (width-a)//2,(height-b)//2,a,b


def _mono(image,framing,w,h):
    iw,ih=image.size
    x,y,a,b=framing.placement(iw,ih,w,h)
    raw=image.convert("RGBA")
    if framing.cover:
        box=(-x*iw/a,-y*ih/b,min(iw,(w-x)*iw/a),min(ih,(h-y)*ih/b))
        raw=raw.resize((w,h),Image.Resampling.LANCZOS,box)
        x=y=0
    else:
        raw=raw.resize((a,b),Image.Resampling.LANCZOS)
    base=Image.new("RGB",(w,h),"black")
    base.paste(raw,(x,y),raw)
    arr=np.asarray(base,dtype=np.int32)
    gray=(arr@np.array([77,150,29],dtype=np.int32)+128)>>8
    if framing.dither:
        c=framing.threshold
        remap=[255 if v==255 else round(v*128/c if v<c else 128+(v-c)*127/(255-c)) for v in range(256)]
        mapped=Image.fromarray(gray.astype(np.uint8)).point(remap)
        mask=np.asarray(mapped.convert("1",dither=Image.Dither.FLOYDSTEINBERG))
    else:
        mask=gray>=framing.threshold
    return np.packbits(np.logical_xor(mask,framing.invert).ravel()[::-1]).tobytes()


def read_input(path):
    """Load a still or evenly sample four frames from a GIF, APNG or WebP."""
    path=Path(path)
    with Image.open(path) as im:
        n=getattr(im,"n_frames",1)
        if n>1200 or im.width*im.height>135_000_000 or (n>1 and im.width*im.height*n>600_000_000):
            raise ValueError("原图过大，请先缩短动画或降低分辨率。")
        out=[]
        for k in ([0] if n==1 else [i*n//4 for i in range(4)]):
            im.seek(k)
            pic=ImageOps.exif_transpose(im)
            pic.thumbnail((2400,2400),Image.Resampling.LANCZOS)
            out.append(pic.convert("RGBA"))
    return out


def compile_file(images,framing):
    if len(images)==1:
        return b"GFXWALL1"+_mono(images[0],framing,304,230)
    if len(images)==4:
        return b"GFXANIM1"+b"".join(_mono(frame,framing,152,115) for frame in images)
    raise ValueError("请选择一张静图、一段动画或四张顺序帧。")


def compile_paths(paths,framing):
    paths=[Path(s) for s in paths]
    if len(paths) not in (1,4):
        raise ValueError("请一次选择一张图片或四张顺序帧。")
    if len(paths)==1 and paths[0].suffix.lower()==".bin":
        if paths[0].stat().st_size!=8748:
            raise ValueError("肩屏 BIN 长度不匹配。")
        raw=paths[0].read_bytes()
    elif (len(paths)==1 and paths[0].resolve()==SOURCE.resolve() and framing==Framing()):
        # Preserve the exact browser-produced 134 / centre / no-dither raster.
        raw=(FIELD/"wallpapers/01/GFXWALL.BIN").read_bytes()
    else:
        images=read_input(paths[0]) if len(paths)==1 else [read_input(p)[0] for p in paths]
        raw=compile_file(images,framing)
    unpack(raw)
    return raw


def unpack(data):
    if len(data)!=8748 or data[:8] not in (b"GFXWALL1",b"GFXANIM1"):
        raise ValueError("肩屏文件格式或长度不匹配。")
    if data[8:] in (bytes(8740),b"\xff"*8740):
        raise ValueError("画面全黑或全白，请调整阈值。")
    n,w,h=(1,304,230) if data[:8]==b"GFXWALL1" else (4,152,115)
    bits=np.unpackbits(np.frombuffer(data[8:],dtype=np.uint8)).reshape(n,w*h)
    return [Image.fromarray((f[::-1].reshape(h,w)*255).astype(np.uint8)).resize((304,230),
            Image.Resampling.NEAREST) for f in bits]


def config_bytes(profiles,manual=""):
    if len(profiles)!=2:
        raise ValueError("需要保留两套仪表模板。")
    data=bytearray(b"GFX23CF1")
    for style,position,mask in profiles:
        if style not in (1,2) or position not in (0,1,2) or not 0<mask<=255:
            raise ValueError("每套仪表至少勾选一个字段。")
        data.extend((style,position,mask,0))
    value=0
    if manual:
        d=date.fromisoformat(manual)
        if not 2000<=d.year<2100:
            raise ValueError("手动日期需在 2000 至 2099 年内。")
        value=int(d.strftime("%Y%m%d"))
    data.extend(struct.pack("<II",int(bool(value)),value))
    return bytes(data)


def parse_config(data):
    if len(data)!=24 or data[:8]!=b"GFX23CF1":
        raise ValueError("无法读取 GFXCFG.BIN。")
    profiles=[tuple(data[at:at+3]) for at in (8,12)]
    flag,value=struct.unpack_from("<II",data,16)
    manual=date.fromisoformat(str(value)).isoformat() if flag else ""
    if config_bytes(profiles,manual)!=data:
        raise ValueError("仪表配置字段无效。")
    return profiles,manual


def preview(frames,motion,step,layout=None,inverse=False):
    """PC composition guide. The camera supplies actual telemetry and its own glyphs."""
    pic=frames[step%len(frames) if 1<=motion<=3 else 0].copy()
    draw=ImageDraw.Draw(pic)
    def star(x,y,r):
        for i in range(-r,r+1):
            if 0<=x+i<304 and 0<=y<230:
                pic.putpixel((x+i,y),255-pic.getpixel((x+i,y)))
            if i!=0 and 0<=x<304 and 0<=y+i<230:
                pic.putpixel((x,y+i),255-pic.getpixel((x,y+i)))
    if motion==4:
        for j in range(1,43):
            star((j*43+9*j*j+((step//3+j)%7))%304,(j*173+step*(j%3+1)*3)%230,j%3)
    elif motion==5:
        for j in range(9):
            d=(step*13+1012-j*7)%1012
            star(7+d if d<290 else 297 if d<506 else 803-d if d<796 else 7,
                 7 if d<290 else d-283 if d<506 else 223 if d<796 else 1019-d,4-j//2)
    if layout:
        style,pos,mask=layout
        tiny=ImageFont.load_default(size=10)
        big=ImageFont.load_default(size=14)
        labels=("MODE","ISO","FOCUS","LUT","MIX","HAZE","BATT","UP")
        values=("A","800","AF-S","Y23","100%","+20","81%",f"00:{step%60:02}")
        selected=[i for i in range(8) if mask & (1<<i)]
        n=len(selected)
        rows=[selected] if n<=4 else [selected[:(n+1)//2],selected[(n+1)//2:]]
        height=76 if style==2 else 40
        y=(226-height*len(rows),4,(230-height*len(rows))//2)[pos]
        for row in rows:
            for i,field in enumerate(row):
                x=152-38*(len(row)-1)+76*i
                cy=y+height//2
                if style==1:
                    draw.rounded_rectangle((x-37,y+2,x+37,y+height-2),4,fill=0,outline=255)
                else:
                    draw.ellipse((x-37,cy-37,x+37,cy+37),fill=0,outline=255)
                    for k in range(30):
                        angle=k*math.pi/15
                        draw.line((x+30*math.sin(angle),cy+30*math.cos(angle),
                                   x+34*math.sin(angle),cy+34*math.cos(angle)),fill=255)
                draw.text((x,cy-8),labels[field],fill=255,font=tiny,anchor="mm")
                draw.text((x,cy+6),values[field],fill=255,font=big,anchor="mm")
            y+=height
    pic=pic.point(lambda p:255 if p>=128 else 0)
    return ImageOps.invert(pic) if inverse else pic
