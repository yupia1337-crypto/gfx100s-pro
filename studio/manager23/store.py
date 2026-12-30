"""Studio library, slot drafts, media snapshots and reversible resource changes.
SPDX-License-Identifier: GPL-2.0-only
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path, PurePosixPath
import io
import os
import json
import re
import tempfile
import ctypes
import shutil
import sys
import subprocess
from dataclasses import asdict
from contextlib import contextmanager

import numpy as np
import lab
import walls
import card_guard

PERSONAL=tuple(f"Y{i:02}.CUB" for i in range(1,40))
SLOTS=tuple(i for i,_ in lab.BOM)+PERSONAL
ALIAS=dict(zip(SLOTS[:6],("Portra400.cube","KodakGold200.cube","Cinestill800T.cube",
        "Vision3_500T.cube","FujiSuperia.cube","MyStyle.cube")))
LUTS=tuple("LUTS/"+a for a in (*SLOTS,*ALIAS.values()))
ASSETS=(*walls.FILES,*LUTS)
SAVE_ROOT=Path(os.getenv("LOCALAPPDATA") or Path.home())/"GFX Camera Studio"/"Library"
JOB_FILE=lab.HERE/"candidate.txt"


def clean(path,directory=False):
    p=Path(path).absolute()
    if (p.resolve(strict=True)!=p or p.is_symlink() or p.is_junction()
            or (not p.is_dir() if directory else not p.is_file() or p.stat().st_nlink!=1)):
        raise ValueError("需使用独立的本地目录和文件，路径含重定向。"+str(path))
    return p


def mkdir(p):
    p=Path(p)
    if not p.exists():
        clean(p.parent,True)
        p.mkdir(exist_ok=True)
    return clean(p,True)


def safe_local(p):
    p=clean(p,True)
    if os.name=="nt" and ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor))!=3:
        raise ValueError("请使用电脑内置磁盘上的文件夹。")
    if any(i.name.upper() in ("GFXLOG","DCIM") for i in (p,*p.parents)):
        raise ValueError("请在 DCIM 和 GFXLOG 以外的位置保存。")
    return p


def save_bytes(path,data,*,replace=False):
    """A write is either a fully read back new file, or no replacement."""
    p=Path(path).absolute()
    parent=clean(p.parent,True)
    if os.path.lexists(p):
        clean(p)
        if not replace:
            raise FileExistsError(f"已存在同名文件，请另选文件名。{p.name}")
    with tempfile.TemporaryDirectory(dir=parent,prefix="gfx-") as td:
        tmp=Path(td)/"data.tmp"
        with tmp.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if tmp.read_bytes()!=data:
            raise OSError("读回内容不一致，请检查剩余空间。")
        if replace:
            tmp.replace(p)
        elif os.name=="nt":
            tmp.rename(p)
        else:
            os.link(tmp,p)
    return p


def json_data(values):
    return (json.dumps(values,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf8")


def unique_name(folder,title,suffix):
    safe=re.sub(r'[\x00-\x1f\.\s<>:"/\\|?*]+',"-",title)[:80].strip(".-") or "GFX"
    if re.fullmatch(r"(?i)con|prn|aux|nul|(?:com|lpt)[0-9]",safe):
        safe="GFX-"+safe
    for i in range(1000):
        p=Path(folder)/(safe+(f"-{i:02}" if i else "")+suffix)
        if not os.path.lexists(p):
            return p
    raise ValueError("同名文件过多。")


def now():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def check_key(rel):
    if rel not in ASSETS:
        raise ValueError("只能处理本版内置的肩屏和 LUT 资源。")
    return rel


def exact_key(name):
    if name not in SLOTS:
        raise ValueError("未知滤镜槽位。")
    return "LUTS/"+name


def joined(root,rel,parents=False):
    p=clean(root,True)
    parts=PurePosixPath(check_key(rel)).parts
    if len(parts)>1:
        p=mkdir(p/"LUTS") if parents else clean(p/"LUTS",True)
    return p/parts[-1]


NODE=re.compile(r"(?:(?:0(?:\.[0-9]*)?|1(?:\.0*)?|\.[0-9]+))")

def valid_cube(data):
    if not data or len(data)>122880:
        raise ValueError("相机用色表须在 120 KiB 以内。")
    size=False
    count=0
    seen=set()
    for raw in data.decode("utf-8-sig").splitlines():
        t=raw.partition("#")[0].split()
        if not t: continue
        if t==["LUT_3D_SIZE","16"] and not size and count==0:
            size=True
        elif t[0] in ("DOMAIN_MIN","DOMAIN_MAX") and len(t)==4 and count==0:
            if t[0] in seen or any(not NODE.fullmatch(q) or float(q)!=(0 if t[0]=="DOMAIN_MIN" else 1) for q in t[1:]):
                raise ValueError("仅支持标准色表范围。")
            seen.add(t[0])
        elif len(t)==3 and size and all(NODE.fullmatch(q) for q in t):
            count+=1
        else:
            raise ValueError("色表格式不支持，请在胶片库中重新导入。")
    if not size or count!=4096:
        raise ValueError("色表需要 4096 个有效颜色节点。")


def validate(rel,data):
    check_key(rel)
    if rel in walls.STILLS: walls.unpack(data)
    elif rel=="GFXCFG.BIN": walls.parse_config(data)
    else: valid_cube(data)
    return data


def read(root,rel):
    p=clean(joined(root,rel))
    if p.stat().st_size>122880:
        raise ValueError("文件过大。"+p.name)
    return validate(rel,p.read_bytes())


def encode_cube(rgb):
    if rgb.shape!=(4096,3) or not np.isfinite(rgb).all():
        raise ValueError("滤镜采样失败。")
    text=io.StringIO()
    text.write(f"# GFX Studio {lab.VERSION}\nLUT_3D_SIZE 16\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n")
    np.savetxt(text,np.clip(rgb,0,1),fmt="%.6f")
    data=text.getvalue().encode("ascii")
    valid_cube(data)
    return data


def convert(path,space="sRGB"):
    path=Path(path).resolve(strict=True)
    if path.suffix.lower() not in (".cube",".cub",".xmp"):
        raise ValueError("导入 .cube、.cub 或 .xmp。")
    import looks,import_looks
    if path.suffix.lower()==".xmp":
        imported=import_looks.from_xmp(path)
    elif space=="sRGB":
        # Preserve 16-cube nodes exactly, especially for existing camera tables.
        return encode_cube(lab.table(lab.Recipe(lut=str(path)))), "sRGB 三维表已转换为相机用 16 阶。",False
    else:
        imported=import_looks.from_cube(path,space)
    rgb=looks.fit.apply_lut(imported.table,looks.SIZE,looks.fit.cube_grid(16))
    return encode_cube(rgb),imported.report,imported.partial


def source_for(rel):
    check_key(rel)
    return (walls.BUNDLED if rel in walls.FILES else lab.bank_info()[0]/"card")/rel


def same(a,b):
    a,b=clean(a),clean(b)
    if a.stat().st_size!=b.stat().st_size:
        return False
    with a.open("rb") as fa,b.open("rb") as fb:
        while True:
            block=fa.read(256*1024)
            if block!=fb.read(256*1024): return False
            if not block: return True


# These panel patches only change the startup pair. Drafts, built-in resources and the
# management software retain their original 0.23.01 version and format.
PANEL_PATCH = lab.PRO/"packages"/"0.23.02"
WALL_PATCH = lab.PRO/"packages"/"0.23.03"
MENU_PATCH = lab.PRO/"packages"/"0.23.04"
DISPLAY_PATCH = lab.PRO/"packages"/"0.23.05"
FX_PATCH = lab.PRO/"packages"/"0.23.06"


def compatible_releases():
    """Compatible packages in version order. The actual upgrade route may skip a build."""
    return lab.PACKAGE,PANEL_PATCH,WALL_PATCH,MENU_PATCH,DISPLAY_PATCH,FX_PATCH


RESOURCE_VERSIONS = tuple(release.name for release in compatible_releases())


def find_version(root):
    root=clean(root,True)
    for release in reversed((lab.PRIOR,*compatible_releases())):
        if all((release/"card"/k).is_file() and (root/k).is_file()
               and same(release/"card"/k,root/k) for k in ("FFINIT.BIN","FFBOOT.BIN")):
            return release.name
    return ""


class Library:
    """Disk drafts live independently of the accepted packages and the card."""
    def __init__(self,root=SAVE_ROOT):
        root=Path(root).absolute()
        if not root.parent.is_dir():
            root.parent.mkdir(parents=True,exist_ok=True)
        self.root=safe_local(mkdir(root))
        self.drafts=mkdir(self.root/"Drafts")
        self.state=mkdir(self.root/"State")
        self.copies=mkdir(self.root/"Snapshots")
        self.films=mkdir(self.root/"LUT")
        self.recipes=mkdir(self.root/"Recipes")
        self.frame_sources=mkdir(self.root/"Framing")
        mkdir(self.drafts/"LUTS")

    def file(self,rel):
        p=joined(self.drafts,rel)
        return clean(p) if os.path.lexists(p) else clean(source_for(rel))

    def bytes(self,rel):
        return validate(rel,self.file(rel).read_bytes())

    def list_drafts(self):
        return [key for key in ASSETS if os.path.lexists(joined(self.drafts,key))]

    def store(self,rel,data):
        validate(rel,data)
        with card_guard.card_write(self.root):
            p=joined(self.drafts,rel,True)
            if p.exists():
                self.snapshot("edit",{rel:read(self.drafts,rel)})
            save_bytes(p,data,replace=True)
        return p

    def set_film(self,name,data,caption):
        rel=exact_key(name)
        checked=validate(rel,data)
        batch={rel:checked}
        if name in ALIAS:
            batch["LUTS/"+ALIAS[name]]=checked
        with card_guard.card_write(self.root):
            _replace(self, self.drafts,batch,"draft",fill=self.bytes)
            titles=self.captions()
            if caption:
                titles[name]=str(caption)[:90]
            else:
                titles.pop(name,None)
            save_bytes(self.state/"films.json",json_data(titles),replace=True)

    def captions(self):
        p=self.state/"films.json"
        if not p.is_file():return {}
        raw=json.loads(clean(p).read_text("utf8"))
        return {k:str(v)[:90] for k,v in raw.items() if k in SLOTS}

    def remember(self,name,recipe):
        name=name.strip()
        if not name or len(name)>60: raise ValueError("方案名需要 1 至 60 个字符。")
        r=asdict(recipe.validate())
        if r["lut"]:
            # Freeze the colour source, so slot edits never change an old recipe.
            data=encode_cube(lab.table(lab.Recipe(lut=r["lut"])))
            path=unique_name(self.films,name,".cub")
            save_bytes(path,data)
            r["lut"]=path.name
        return save_bytes(unique_name(self.recipes,name,".json"),json_data({"name":name,"recipe":r}))

    def recall(self,path):
        p=clean(path)
        if p.parent!=self.recipes or p.suffix.lower()!=".json" or p.stat().st_size>32768:
            raise ValueError("无效方案。")
        cfg=json.loads(p.read_text("utf8"))
        r=cfg["recipe"]
        if r.get("lut"):
            full=clean(self.films/r["lut"])
            if full.parent!=self.films or full.suffix.lower()!=".cub":
                raise ValueError("方案色表路径无效。")
            valid_cube(full.read_bytes())
            r["lut"]=str(full)
        return str(cfg["name"])[:60],lab.Recipe(**r).validate()

    def snapshot(self,kind,assets,label=""):
        if kind not in ("draft","card","edit","read","export","import","before"):
            raise ValueError("未知备份类型。")
        folder=mkdir(self.copies/(now()+"-"+kind))
        for rel,data in assets.items():
            save_bytes(joined(folder,rel,True),validate(rel,data))
        meta={"type":kind,"label":str(label),"assets":list(assets),"version":lab.VERSION}
        if kind in ("draft","edit"):
            meta["titles"]={k:v for k,v in self.captions().items() if exact_key(k) in assets}
        save_bytes(folder/"manifest.json",json_data(meta))
        return folder

    def retrieve(self,folder):
        d=clean(folder,True)
        if d.parent!=self.copies:
            raise ValueError("请选择本机资料库快照。")
        f=clean(d/"manifest.json")
        if f.stat().st_size>65536: raise ValueError("快照清单过大。")
        meta=json.loads(f.read_text("utf8"))
        keys=meta.get("assets",[])
        if not keys or len(keys)>len(ASSETS) or len(set(keys))!=len(keys) or meta["version"]!=lab.VERSION:
            raise ValueError("快照清单不完整。")
        return {k:read(d,k) for k in keys}

    def restore_to_drafts(self,folder):
        values=self.retrieve(folder)
        titles=json.loads(clean(Path(folder)/"manifest.json").read_text("utf8")).get("titles",{})
        if not isinstance(titles,dict):raise ValueError("快照标题不完整。")
        current=self.captions()
        labels=current.copy()
        for k in SLOTS:
            if exact_key(k) in values:
                labels.pop(k,None)
                if k in titles:labels[k]=str(titles[k])[:90]
        with card_guard.card_write(self.root):
            result=_replace(self,self.drafts,values,"draft",fill=self.bytes)
            if labels!=current:save_bytes(self.state/"films.json",json_data(labels),replace=True)
            return result

    def export(self,destination,keys=ASSETS):
        if not keys: raise ValueError("请先选择资源。")
        root=safe_local(destination)
        dst=unique_name(root,"GFX-Resources-"+now(),"")
        with card_guard.card_write(self.root),tempfile.TemporaryDirectory(dir=root,prefix="gfx-") as td:
            stage=Path(td)/"resources"
            stage.mkdir()
            for k in keys:
                data=self.bytes(k)
                save_bytes(joined(stage,k,True),data)
                if read(stage,k)!=data: raise OSError("导出读回失败。"+k)
            stage.rename(dst)
        return dst


def _replace(lib,root,assets,kind,*,fill=None,identity=None):
    """Write only named resources with durable backups, readback and reversible failure."""
    clean(root,True)
    existing={}
    if not assets: raise ValueError("没有要写入的文件。")
    if identity: identity()
    for rel,data in assets.items():
        validate(rel,data)
        existing[rel]=fill(rel) if fill else read(root,rel)
    changed={rel:data for rel,data in assets.items() if data!=existing[rel]}
    if not changed:
        return None,[]
    snapshot=lib.snapshot(kind,{k:existing[k] for k in changed},root)
    if lib.retrieve(snapshot)!={k:existing[k] for k in changed}:
        raise OSError("备份不完整，已停止写入。")
    if identity: identity()
    touched=[]
    try:
        for k,b in changed.items():
            p=joined(root,k)
            if not fill and read(root,k)!=existing[k]:
                raise ValueError(f"写入前资源已经改变，停止处理。{k}")
            touched.append(k)
            save_bytes(p,b,replace=True)
            if read(root,k)!=b: raise OSError("写入读回失败。"+k)
        if identity: identity()
    except BaseException as err:
        try:
            if identity: identity()
            for k in reversed(touched):
                p=joined(root,k)
                if p.exists():
                    current=clean(p).read_bytes()
                    if current==existing[k]: continue
                    if current!=changed[k]:
                        raise OSError(f"{k} 已在程序外改变。")
                save_bytes(p,existing[k],replace=True)
                if read(root,k)!=existing[k]: raise OSError(k)
        except Exception as recovery:
            raise OSError(f"写入中断，请保留介质。先前文件位于 {snapshot}。{recovery}") from err
        raise OSError("未完成写入。已恢复涉及的资源。"+str(err)) from err
    return snapshot,list(changed)


def _drive(path):
    root=clean(path,True)
    if not re.fullmatch(r"[A-Z]:\\",str(root).upper()):
        raise ValueError("请选择读卡器的根目录。")
    letter=root.drive[0].upper()
    result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
        "$ErrorActionPreference='Stop';$v=Get-Volume -DriveLetter "+letter+
        ";if ($v.FileSystemLabel -eq 'GFX-DEMO' -and $v.Size -eq 512074186752 "
        "-and $v.FileSystem -eq 'exFAT' -and $v.SizeRemaining -gt 16777216) {'GFX-DEMO'}"],
        capture_output=True,timeout=15,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if result.returncode or result.stdout.strip()!=b"GFX-DEMO" or find_version(root) not in RESOURCE_VERSIONS:
        raise ValueError(f"需要安装 {RESOURCE_VERSIONS[0]} 至 {RESOURCE_VERSIONS[-1]} 的 512 GB GFX-DEMO 测试卡。")
    return root


def sync(lib,root,keys,*,original=False,source=None,expected_version=None):
    """User-triggered only. Never touches pictures, logs or boot files."""
    root=Path(root)
    with card_guard.card_write(lib.root):
        def identify():
            selected=_drive(root)
            if expected_version is not None and find_version(selected)!=expected_version:
                raise ValueError("测试卡版本已变化，请重新读取并确认目标。")
            return selected
        root=identify()
        assets={k:(read(source,k) if source else
                   validate(k,clean(source_for(k)).read_bytes()) if original else lib.bytes(k)) for k in keys}
        for name,alias in ALIAS.items():
            long_name="LUTS/"+alias
            short_name=exact_key(name)
            if short_name in assets or long_name in assets:
                if assets.get(long_name)!=assets.get(short_name):
                    raise ValueError("具名滤镜须连同对应的短文件名一起同步。")
        return _replace(lib,root,assets,"card",identity=identify)


def backup(lib,root):
    root=clean(root,True)
    if find_version(root) not in RESOURCE_VERSIONS: raise ValueError("未找到兼容的肩屏和滤镜资源。")
    with card_guard.card_write(lib.root):
        return lib.snapshot("read",{k:read(root,k) for k in ASSETS},root)
