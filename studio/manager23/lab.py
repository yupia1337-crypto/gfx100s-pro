"""GFX Studio non-destructive film development. GPL-2.0-only."""
from __future__ import annotations
from dataclasses import dataclass, replace
from datetime import datetime, date as calendar
from pathlib import Path
import ctypes as ct
import io
import json
import sys
import tempfile
import os
import functools

import numpy as np
from PIL import Image, ImageFilter, ImageOps, ImageCms, ExifTags

HERE = Path(__file__).resolve().parent
STUDIO = HERE.parent
BASE = STUDIO.parent
PRO = BASE/"gfx-pro"
FIELD = PRO/"field23"
VERSION = "0.23.01"
PACKAGE = PRO/"packages"/VERSION
PRIOR = PRO/"packages"/"0.22.01"
sys.path.insert(0,str(STUDIO))
Image.MAX_IMAGE_PIXELS = 135_000_000  # includes native 11648 x 8736 and 11664 x 8749 files
STYLES = ("关闭","橘色点阵","琥珀数码","白色印相","竖排朱红")
LEVELS = ("关闭","弱","标准","强")
PHOTO_EXT = {".jpg",".jpeg",".png",".tiff",".tif",".webp",".raf",".bmp"}
BUILT_IN = ("Portra 400","Kodak Gold 200","CineStill 800T","Vision3 500T","Superia X-TRA 400","My Style")
BOM = [("LOOK%02d.CUB"%(i+1),n) for i,n in enumerate(BUILT_IN)] + [
    ("RA.CUB","Reala Ace"),("FC.CUB","Forte Chrome"),("WPLUS.CUB","W+"),("USER.CUB","USER")]


@functools.lru_cache(maxsize=1)
def bank_info():
    package = PACKAGE if (PACKAGE/"yupia.json").is_file() else PRIOR
    entries = json.loads((package/"yupia.json").read_text("utf8"))
    if len(entries)!=39 or [x["file"] for x in entries]!=[f"Y{i:02}.CUB" for i in range(1,40)]:
        raise ValueError("个人胶片目录不完整。")
    return package, BOM+[(e["file"],e["label"].split(" ",1)[0]+"  "+e["name"]) for e in entries]


@dataclass(frozen=True)
class Recipe:
    lut: str = ""
    strength: int = 100
    haze: int = 0
    red: int = 0
    glow: int = 0
    style: int = 0
    opacity: int = 85
    manual: str = ""

    def validate(self):
        if (self.strength not in (50,75,100,125,150) or self.haze not in range(-100,101,20)
                or self.red not in range(4) or self.glow not in range(4)
                or self.style not in range(len(STYLES)) or self.opacity not in range(1,101)):
            raise ValueError("调色参数超出范围。")
        if self.manual:
            day = calendar.fromisoformat(self.manual)
            if not 2000<=day.year<=2099:
                raise ValueError("日期戳支持 2000 至 2099 年。")
        return self


@functools.lru_cache(maxsize=1)
def _lib():
    dll = ct.CDLL(str(HERE/"gfx_studio_fx.dll"))
    p,u=ct.c_void_p,ct.c_uint32
    dll.lab_capacity.restype=u
    dll.lab_capacity.argtypes=[]
    dll.lab_rgb.restype=ct.c_int
    dll.lab_rgb.argtypes=[p,u,u,u,p,u,p,u,u,u,u,u,p]
    if not 21000<=dll.lab_capacity()<=22000:
        raise RuntimeError("渲染库版本与当前管理器不匹配。")
    return dll


def day_text(text):
    if not text:
        return ""
    try:
        d=calendar.fromisoformat(str(text)[:10].replace(":","-"))
        if 2000<=d.year<=2099:
            return d.isoformat()
    except (ValueError,TypeError):
        pass
    return ""


def open_photo(path, limit=1600):
    """Return an oriented sRGB image, the actual shot date if present, and selected EXIF fields."""
    path=Path(path)
    if path.suffix.lower() not in PHOTO_EXT:
        raise ValueError("请选择 JPEG、RAF、PNG、TIFF 或 WebP。")
    exif=Image.Exif()
    if path.suffix.lower()==".raf":
        import rawpy
        with rawpy.imread(str(path)) as raw:
            width,height=raw.sizes.width,raw.sizes.height
            if width*height>135_000_000:
                raise ValueError("RAW 尺寸大于 135 MP。")
            try:
                th=raw.extract_thumb()
                with Image.open(io.BytesIO(th.data)) as tmp:
                    tags=tmp.getexif()
                    original=tags.get_ifd(34665).get(36867,"") or tags.get(306,"")
            except (ValueError, TypeError, OSError, rawpy.LibRawError):
                original=""
            data=raw.postprocess(use_camera_wb=True, no_auto_bright=True, half_size=bool(limit),
                output_color=rawpy.ColorSpace.sRGB, output_bps=8, gamma=(2.4,12.92))
            image=Image.fromarray(data)
            if limit:
                image.thumbnail((limit,limit),Image.Resampling.LANCZOS)
    else:
        with Image.open(path) as src:
            if src.width*src.height>135_000_000:
                raise ValueError("图片尺寸大于 135 MP。")
            tags=src.getexif()
            try:
                vals=tags.get_ifd(34665)
            except (OSError,TypeError,ValueError,KeyError):
                vals={}
            original=vals.get(36867) or tags.get(36867) or vals.get(36868) or ""
            for tag in (271,272,315,33432,270):
                if tags.get(tag):
                    exif[tag]=tags[tag]
            # Do not transplant embedded thumbnails, GPS or stale offsets to a new JPEG.
            fields={k:vals[k] for k in (33434,33437,34855,36867,36868,37380,37383,37385,37386,42035,42036)
                    if k in vals}
            if fields:
                exif[34665]=fields
            if limit:
                if src.format=="JPEG":
                    src.draft("RGB",(max(1,limit//2),max(1,limit//2)))
                src.thumbnail((limit,limit),Image.Resampling.LANCZOS)
            data=ImageOps.exif_transpose(src)
            profile=src.info.get("icc_profile")
            if profile:
                try:
                    image=ImageCms.profileToProfile(data,ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                        ImageCms.createProfile("sRGB"),outputMode="RGB")
                except (ImageCms.PyCMSError,OSError,ValueError):
                    image=data.convert("RGB")
            elif data.mode=="CMYK":
                raise ValueError("无色彩配置的 CMYK 图片，请先转换为 sRGB。")
            else:
                image=data if data.mode=="RGB" else data.convert("RGB")
    exif[274]=1
    exif[305]="GFX Studio "+VERSION
    if original:
        exif[34665]={**exif.get(34665,{}),36867:original}
    return image,day_text(original),exif


@functools.lru_cache(maxsize=60)
def _bundled_lut(path):
    """Only immutable releases. User assets always go through the live parser."""
    import looks
    return looks.cube_source(path)


def _grade(path,strength,haze):
    import looks as looks
    grid=looks.fit.cube_grid(16).astype(np.float32)
    if path:
        if Path(path).suffix.lower()==".xmp":
            from import_looks import from_xmp
            table=looks.fit.apply_lut(from_xmp(path).table,looks.SIZE,grid)
        else:
            p=Path(path)
            if p.parent in (PACKAGE/"card"/"LUTS",PRIOR/"card"/"LUTS"):
                table,n,lo,hi=_bundled_lut(p)
            else:table,n,lo,hi=looks.cube_source(path)
            if n!=16 or (lo!=0).any() or (hi!=1).any():
                table=looks.fit.apply_lut(table,n,np.clip((grid-lo)/(hi-lo),0,1))
        table=np.clip(grid+(np.clip(table,0,1)-grid)*(strength/100.0),0,1)
    else:
        table=grid
    rgb=np.rint(table*4095).astype(np.int32)
    if haze:
        rows=json.loads((PRO/"field20/haze.json").read_text("utf8"))
        row=next(v for v in rows if v["value"]==haze)
        y=(rgb @ np.array([54,183,19],dtype=np.int32)+128)>>8
        i,f=y>>8,y&255
        def lerp(key):
            a=np.array(row[key],dtype=np.int32)
            return (256*a[i]+f*(a[i+1]-a[i]))[:,None]
        rgb=np.clip(((lerp("curve")<<11)+lerp("scale")*(rgb-y[:,None])+16384)>>15,0,4095)
    return rgb.astype(np.float32)/4095.0


def table(recipe):
    recipe.validate()
    return _grade(recipe.lut,recipe.strength,recipe.haze)


def film(image,recipe):
    if not recipe.lut and not recipe.haze:
        return image
    return image.filter(ImageFilter.Color3DLUT(16,table(recipe).reshape(-1).tolist()))


def develop(image,recipe,shot_date=""):
    recipe.validate()
    if image.mode!="RGB":
        image=image.convert("RGB")
    if recipe.style:
        day=day_text(recipe.manual or shot_date)
        if not day:
            raise ValueError("缺少有效的 EXIF 拍摄日期，请指定印相日期。")
    else:
        day=""
    photo=film(image,recipe)
    if not (recipe.red or recipe.glow or recipe.style):
        return photo,{"light":False,"changed":False,"marks":0,"pairs":0,"date":day}
    portrait=photo.height>photo.width
    if portrait:
        photo=photo.transpose(Image.Transpose.ROTATE_90)
    w,h=photo.size
    if w>12288 or h>9216:
        raise ValueError("渲染范围为 12288 × 9216 以内的横片或竖片。")
    src=np.array(photo,dtype=np.uint8,copy=True,order="C")
    work=np.empty((h,(w+1)//2,4),dtype=np.uint8)
    stats=(ct.c_uint32*3)()
    dll=_lib()
    arena=ct.create_string_buffer(dll.lab_capacity())
    result=dll.lab_rgb(src.ctypes.data,w,h,src.nbytes,work.ctypes.data,work.nbytes,arena,
                       recipe.red,recipe.glow,int(day.replace("-","") or "0"),recipe.style,recipe.opacity,stats)
    if result!=1:
        if result==-6:
            raise ValueError("照片太小，放不下日期戳。请换用更大尺寸。")
        raise ValueError("渲染器中止，本次不保存。错误码 "+str(result))
    out=Image.fromarray(src)
    if portrait:
        out=out.transpose(Image.Transpose.ROTATE_270)
    return out,{"light":bool(stats[0]&1),"changed":bool(stats[0]&2),"marks":int(stats[1]),"pairs":int(stats[2]),"date":day}


def export_jpeg(path,target,recipe):
    """Full-resolution development. Never overwrite the input or an existing result."""
    src=Path(path).resolve(strict=True)
    target=Path(target)
    if target.suffix.lower() not in (".jpg",".jpeg") or target.exists() or target.is_symlink():
        raise ValueError("请选择全新的 JPG 文件名，原片和已导出的副本均会保留。")
    import store
    folder=store.safe_local(target.parent)
    target=folder/target.name
    pic,day,tags=open_photo(src,0)
    result,stats=develop(pic,recipe,day)
    del pic
    with tempfile.TemporaryDirectory(prefix="gfx-export-",dir=folder) as td:
        ready=Path(td)/"photo.jpg"
        result.save(ready,"JPEG",quality=97,subsampling=0,exif=tags,
                    icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
        with Image.open(ready) as test:
            if test.size!=result.size or test.format!="JPEG":
                raise ValueError("输出照片尺寸不一致。")
            test.load()
        # Windows rename refuses to replace any existing destination.
        if os.name=="nt":
            ready.rename(target)
        else:
            os.link(ready,target)
    return str(target),stats
