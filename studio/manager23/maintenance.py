"""Read-only inventory, reversible release handoff. GPL-2.0-only."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import subprocess
import re
from typing import NamedTuple
import json
import shutil
import os
import store
import lab
import observe
import walls
import card_guard

HISTORY=lab.PRO/"history"
ISSUE=re.compile(r"sd-E-0\.23\.01-[0-9]{8}-[0-9]{6}-[0-9]{3}")


class PatchRoute(NamedTuple):
    code: str
    drive: str
    prior: str


# The test card moved to F with 0.23.04 installed. 0.23.05 was a local build.
PATCH_ROUTES={
    "0.23.02":PatchRoute("2302","E","0.23.01"),
    "0.23.03":PatchRoute("2303","E","0.23.02"),
    "0.23.04":PatchRoute("2304","E","0.23.03"),
    "0.23.05":PatchRoute("2305","E","0.23.04"),
    "0.23.06":PatchRoute("2306","F","0.23.04"),
}
PATCH_CODES={v:route.code for v,route in PATCH_ROUTES.items()}
_PREFIXES="|".join(re.escape(f"{route.drive}-{v}") for v,route in PATCH_ROUTES.items())
PATCH_ISSUE=re.compile(r"sd-(?=(?:"+_PREFIXES+r")-)(?P<drive>[EF])-(?P<version>[0-9.]+)"
                       r"-(?P<stamp>[0-9]{8}-[0-9]{6}-[0-9]{3})")
JOB_FORMAT=re.compile(r"run-[0-9]{8}-[0-9]{6}-[0-9]{6}")
LABEL={"draft":"草稿替换前","card":"同步到卡前","edit":"编辑前","read":"卡上资源",
       "before":"恢复前","export":"导出","import":"导入"}


def release_job():
    job=store.clean(store.JOB_FILE).read_text("utf-8-sig").strip()
    if not JOB_FORMAT.fullmatch(job):
        raise ValueError("本机版本记录无效。")
    return job


def list_copies(lib):
    found=[]
    for folder in sorted(lib.copies.iterdir(),reverse=True):
        try:
            f=store.clean(store.clean(folder,True)/"manifest.json")
            if f.stat().st_size>65536:continue
            obj=json.loads(f.read_text("utf8"))
            if obj.get("version")!=lab.VERSION:continue
            keys=obj.get("assets",[])
            if type(keys)!=list or not keys or not set(keys)<=set(store.ASSETS):continue
            moment=datetime.strptime(folder.name[:15],"%Y%m%d-%H%M%S").strftime("%m/%d  %H:%M:%S")
            found.append((folder,moment,LABEL[obj["type"]],keys))
        except (ValueError,AttributeError,TypeError,KeyError,OSError):
            continue
    return found


def rollback_drive(version):
    return PATCH_ROUTES[version].drive if version in PATCH_ROUTES else "E"


def rollback_target(version):
    return PATCH_ROUTES[version].prior if version in PATCH_ROUTES else lab.PRIOR.name


def patch_job(root, name):
    match=PATCH_ISSUE.fullmatch(name)
    if not match:
        raise ValueError("回退记录名称无效。")
    version=match["version"]
    prior=next(p for p in store.compatible_releases() if p.name==rollback_target(version))
    folder=store.clean(HISTORY/name,True)
    mirror=store.clean(root/"GFXBACK"/("D"+PATCH_CODES[version]+"-"+match["stamp"]),True)
    note=store.clean(folder/"session.txt").read_text("utf8")
    parts=note.splitlines()
    if (len(parts)!=3 or not JOB_FORMAT.fullmatch(parts[1])
        or note!=f"{prior.name} -> {version}\n{parts[1]}\n{name}\n"
        or note!=store.clean(mirror/"session.txt").read_text("utf8")
        or any(folder.glob("rollback-*.txt"))
        or not all(store.same(folder/"previous"/n,mirror/"OLD"/n)
                   and store.same(folder/"previous"/n,prior/"card"/n)
                   for n in ("FFINIT.BIN","FFBOOT.BIN"))):
        raise ValueError("肩屏补丁回退记录与当前测试卡不匹配。")
    return parts[1]


def rollback_choices(root):
    """Only offer the matching, still-active on-card transaction."""
    result=[]
    current=store.find_version(root)
    if root in (Path("E:/"),Path("F:/")) and root!=Path(rollback_drive(current)+":/"):
        return result
    if current in PATCH_CODES:
        for p in sorted(HISTORY.glob(f"sd-{rollback_drive(current)}-{current}-*"),reverse=True):
            try:
                patch_job(root,p.name)
                result.append(p.name)
            except (ValueError,OSError):
                pass
        return result
    job=release_job()
    for p in sorted(HISTORY.glob("sd-E-0.23.01-*"),reverse=True):
        if not ISSUE.fullmatch(p.name):continue
        try:
            folder=store.clean(p,True)
            b=store.clean(root/"GFXBACK"/("D2301-"+p.name.removeprefix("sd-E-0.23.01-")),True)
            text=f"0.22.01 -> 0.23.01\n{job}\n{p.name}\n"
            if (not any(folder.glob("rollback-*.txt"))
                    and all(store.clean(f/"session.txt").read_text("utf8")==text for f in (b,folder))
                    and (folder/"previous").is_dir()):
                result.append(p.name)
        except (ValueError,OSError):
            pass
    return result


def inventory(root):
    root=store.clean(root,True)
    info=observe.card_info(root)
    root=store.clean(info["root"],True)
    logs=root/"GFXLOG"
    n=sum(1 for p in store.clean(logs,True).iterdir()
          if p.suffix.lower()==".csv" and p.is_file()) if info["has_logs"] else 0
    current=store.find_version(root)
    drive=rollback_drive(current)
    target=root==Path(drive+":/")
    avail=sum(1 for f in walls.STILLS if (root/f).is_file())
    return dict(root=root,current=current,e=root==Path("E:/"),f=root==Path("F:/"),
                rollback_drive=drive,rollback_root=target,free=shutil.disk_usage(root).free,logs=n,
                choices=rollback_choices(root) if target and current!=lab.PRIOR.name else [],
                films=info["lut_count"],walls=avail,has_boot=info["has_boot"])


def run_pipeline(lib,action,root=None,transaction=None):
    """A single allowlisted command. The release tool owns backups, media checks and recovery."""
    patch=action=="rollback" and transaction and PATCH_ISSUE.fullmatch(transaction)
    if action not in {"check","preflight","deploy","rollback"}:
        raise ValueError("未识别的版本操作。")
    if action=="rollback" and not patch and not (transaction and ISSUE.fullmatch(transaction)):
        raise ValueError("回退记录名称无效。")
    drive=patch["drive"] if patch else "E"
    if action!="check":
        target=Path(drive+":/")
        if root is None or Path(root)!=target or store.clean(root,True)!=target:
            raise ValueError(f"版本操作需要在测试卡的 {drive} 盘根目录进行。")
    job=patch_job(Path(root),transaction) if patch else release_job()
    args=["--job",job]
    if action=="check":
        args+=["--check-only"]
    elif action in ("deploy","preflight"):
        args+=["--deploy","E","--backup","auto"]
        if action=="preflight":args+=["--preflight"]
    else:
        if not transaction or transaction not in rollback_choices(Path(root)):
            raise ValueError("未匹配到卡上的回退记录。")
        args+=["--rollback",drive,"--backup",transaction]
    runner=store.clean(lab.PRO/"field18"/"run_release.py")
    with card_guard.card_write(lib.root):
        flag="--field"+PATCH_CODES[patch["version"]] if patch else "--field2301"
        cmd=["py.exe","-3.14","-B","-X","utf8",str(runner),flag,*args]
        env={**os.environ,"PYTHONIOENCODING":"utf-8"}
        result=subprocess.run(cmd,cwd=lab.BASE,env=env,capture_output=True,encoding="utf8",errors="replace",
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        log=result.stdout+"\n"+result.stderr
        log_dir=store.mkdir(lib.root/"Releases")
        dest=log_dir/(store.now()+"-"+action+".txt")
        store.save_bytes(dest,log.encode("utf8"))
        if result.returncode or "PASS PIPELINE / "+job not in result.stdout.splitlines():
            message=[s.strip() for s in log.splitlines() if s.strip()]
            tail=message[-1][:350] if message else "没有返回执行结果"
            raise RuntimeError("版本工具未确认完成。请保留原卡和回退记录。\n"+tail+"\n"+str(dest))
        if action=="check":
            return "本机发布包已复核，卡上内容保持原状。",dest
        if action=="preflight":
            m=re.search(r"^PASS target preflight, no media writes (\d+) CSV\s*$",result.stdout,re.M)
            if not m:raise RuntimeError("未收到只读预检回执。")
            return f"预检通过，已识别 {m[1]} 份 CSV 日志。可以开始备份升级。",dest
        if action=="deploy":
            m=re.search(r"^START deploy E GFX-DEMO (sd-E-[0-9.-]+)\s*$",result.stdout,re.M)
            if not m or not ISSUE.fullmatch(m[1]):
                raise RuntimeError("升级结束，未匹配到备份目录。请查看执行记录。")
            receipt=store.clean(HISTORY/m[1]/"deployment.txt")
            if job not in receipt.read_text("utf8") or store.find_version(root)!=lab.VERSION:
                raise RuntimeError("未确认安装回执和当前启动文件，请保留原卡。")
            return "已安装 "+lab.VERSION+"，旧版和日志已备份。实机拍摄结果待确认。",receipt
        folder=store.clean(HISTORY/transaction,True)
        receipt=next(iter(sorted(folder.glob("rollback-*.txt"),reverse=True)),None)
        previous=rollback_target(patch["version"]) if patch else lab.PRIOR.name
        note=store.clean(receipt).read_text("utf8") if receipt else ""
        valid=note.startswith(f"{previous} -> {patch['version']}\n{job}\n{transaction}\n") if patch else job in note
        if not valid or store.find_version(root)!=previous:
            raise RuntimeError("请保留原卡，未确认回退结果。")
        return "已回退至 "+previous+"，保留拍摄和日志。",receipt


def group(lib,selector):
    drafts=set(lib.list_drafts())
    if selector==3:return store.ASSETS
    if selector==1:drafts.intersection_update(walls.FILES)
    if selector==2:drafts.intersection_update(store.LUTS)
    # A short filename and its long alias always move together.
    for short,long_name in store.ALIAS.items():
        names={store.exact_key(short),"LUTS/"+long_name}
        if names&drafts:drafts.update(names)
    return tuple(k for k in store.ASSETS if k in drafts)


def describe(keys):
    n=sum(k in walls.STILLS for k in keys)
    f=sum(k.startswith("LUTS/") and k[5:] in store.SLOTS for k in keys)
    return "   ·   ".join([part for part in (
        f"{n} 张壁纸" if n else "","仪表与日期" if "GFXCFG.BIN" in keys else "",
        f"{f} 款胶片" if f else "") if part]) or "暂无草稿"
