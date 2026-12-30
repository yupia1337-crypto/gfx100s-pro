"""Assemble a local, versioned GFX100S handoff. No SD paths or device actions.
Run under the private Studio runtime from the project directory.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
from pathlib import Path
import json
import tempfile
import subprocess
import os
import sys
import re
import shutil

import lab,store,walls,maintenance as mt

ROOT=lab.PRO/"deliveries"
FINAL=ROOT/lab.VERSION
ROLLBACK="rollback-"+lab.PRIOR.name+"/card"
EX=lab.PRO/"field2301"/"examples"
APP="GFX Camera Studio.exe"
JOB=mt.release_job()
BOOT=("FFBOOT.BIN","FFINIT.BIN","GFXLOG/BLACKBOX.TXT","GFXLOG/ENABLE.TXT")
REPORTS=("build_check","panel_check","render_check","wall_card")


def require(test,note):
    if not test:raise ValueError(note)


def inputs():
    return {APP:lab.BASE/APP,"使用说明.html":lab.HERE/"使用说明.html",
            "肩屏换图.html":lab.FIELD/"肩屏换图.html",
            "先看这里.txt":lab.HERE/"first_read.txt",
            "技术说明.md":lab.PRO/"field2301"/"README.md",
            "示例/01-静态壁纸.png":lab.FIELD/"wallpapers"/"01"/"preview.png",
            "示例/02-肩屏布局.png":lab.FIELD/"panel"/"example.png",
            "示例/03-月球轨道.gif":EX/"WALL04.gif",
            "示例/04-海面.gif":EX/"WALL06.gif",
            "示例/05-日期戳.png":lab.FIELD/"examples"/"dates.png",
            "示例/06-电脑光效.png":lab.FIELD/"examples"/"optics.png",
            "示例/07-模拟相机渲染.png":EX/"arm-scene.png",
            "示例/08-光效测试图.png":EX/"lamp-chart.png",
            "evidence/arm-scene.json":EX/"arm-scene.json",
            "evidence/desktop-JPEG.json":EX/"_DSF0066-H3-B2-D1.json",
            "evidence/bench.txt":lab.FIELD/"examples"/"bench.txt",
            **{f"evidence/{r}-verified.txt":lab.PRO/"work"/lab.VERSION/JOB/(r+"-verified.txt")
               for r in REPORTS}}


def copies():
    files=inputs()
    for prefix,version in (("card",lab.PACKAGE),(ROLLBACK,lab.PRIOR)):
        main=version/"card"
        for k in (*BOOT,*store.LUTS):
            files[prefix+"/"+k]=main/k
    for k in walls.FILES:files["card/"+k]=walls.BUNDLED/k
    files[ROLLBACK+"/GFXWALL.BIN"]=lab.PRO/"field21"/"GFXWALL.BIN"
    return files


def package_summary(folder):
    lines=[]
    for prefix,version,frames in (("card",lab.VERSION,(1,1,1,4,1,4)),(ROLLBACK,lab.PRIOR.name,(1,))):
        path=store.clean(folder/prefix,True)
        meta=mt.inventory(path)
        require(not meta["e"] and meta["current"]==version and meta["has_boot"],"Version or location")
        require(meta["logs"]==0 and meta["walls"]==len(frames) and meta["films"]==55,"Unexpected inventory")
        files={p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()}
        resources=store.ASSETS if prefix=="card" else (*store.LUTS,"GFXWALL.BIN")
        require(files==set((*BOOT,*resources)),f"Incorrect file list {prefix}")
        for k in resources:store.read(path,k)
        for short,long in store.ALIAS.items():
            require(store.same(path/store.exact_key(short),path/"LUTS"/long),"LUT name mismatch")
        for name,n in zip(walls.STILLS,frames):
            require(len(walls.unpack(store.read(path,name)))==n,name)
        lines.append(f"PASS {version} {len(files)} files, {len(frames)} wall slots, {sum(frames)} stored frames, 49 look slots, 6 aliases")
    require(store.same(folder/"card/GFXW02.BIN",folder/ROLLBACK/"GFXWALL.BIN"),"Earlier image mismatch")
    require(store.same(folder/"card/GFXWALL.BIN",lab.FIELD/"wallpapers/01/GFXWALL.BIN"),"User image mismatch")
    with tempfile.TemporaryDirectory(dir=ROOT,prefix="resource-") as td:
        lib=store.Library(Path(td)/"lib")
        b=store.backup(lib,folder/"card")
        values=lib.retrieve(b)
        require(len(values)==62 and all(values[k]==store.read(folder/"card",k) for k in store.ASSETS),"Snapshot")
        require(lib.restore_to_drafts(b)==(None,[]) and not lib.list_drafts(),"Repeated restore should be idle")
        # Make all 62 inputs different on a throwaway local library. Verify
        # change detection and recovery, including the six long LUT names.
        profiles,_=walls.parse_config(values["GFXCFG.BIN"])
        alternates={"GFXCFG.BIN":walls.config_bytes(profiles,"2028-02-29")}
        for i,k in enumerate(walls.STILLS):
            alternates[k]=values[walls.STILLS[(i+1)%len(walls.STILLS)]]
        for key in store.LUTS:
            alternates[key]=next(values[n] for n in store.LUTS if values[n]!=values[key])
        for k,v in alternates.items():
            store.save_bytes(store.joined(lib.drafts,k),store.validate(k,v))
        saved,changed=lib.restore_to_drafts(b)
        require(set(changed)==set(store.ASSETS) and lib.retrieve(saved)==alternates,"Reversible restore")
        require(set(lib.list_drafts())==set(store.ASSETS),"Incomplete draft")
        out=lib.export(Path(td))
        require(all(store.same(out/k,folder/"card"/k) for k in store.ASSETS),"Export differs")
        lines.append("PASS Studio read-only inventory -> snapshot -> 62 drafts -> export -> exact file readback")
    return lines


def file_check(folder):
    folder=store.safe_local(folder)
    for name,src in copies().items():
        require(store.same(src,folder/name),"File has changed "+name)
    for rep in REPORTS:
        report=folder/"evidence"/(rep+"-verified.txt")
        require(report.read_text("utf8").rstrip().endswith(" / "+JOB),"Mismatched job "+rep)
    record=json.loads((folder/"evidence/arm-scene.json").read_text("utf8"))
    require(record["job"]==JOB and len(record["results"])==3 and
            all(t["regions"]==12 and t["comparable"] for t in record["results"]),"Lamp scene")
    output=package_summary(folder)
    output.append("PASS 12 controlled lamps in 3 emulated exposures. Host JPEG; no hardware assertion.")
    return output


def units(folder):
    env={**os.environ,"QT_QPA_PLATFORM":"offscreen","PYTHONDONTWRITEBYTECODE":"1"}
    proc=subprocess.run([sys.executable,"-B","-X","utf8","-m","unittest","discover","-s",
                        str(lab.HERE),"-p","test_*.py"],cwd=lab.BASE,env=env,capture_output=True,
                        encoding="utf8",errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    text=proc.stderr.strip()
    m=re.search(r"Ran ([0-9]+) tests in ([0-9.]+)s",text)
    if proc.returncode or not text.endswith("OK") or not m or int(m[1])<56:
        note=lab.HERE/"build"/("tests-failed-"+store.now()+".txt")
        note.write_text(proc.stdout+"\n"+proc.stderr,"utf8")
        raise RuntimeError("Review test results at "+str(note))
    return f"PASS Studio {m[0]}, private runtime {sys.version.split()[0]}"


def launch(folder):
    b=lab.HERE/"build"
    existing=set(b.glob("check-*.txt"))
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        proc=subprocess.run([str(folder/APP),"--self-check"],cwd=work,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    fresh=list(set(b.glob("check-*.txt"))-existing)
    require(proc.returncode==0 and len(fresh)==1,"Launcher failed, see manager23/build")
    result=store.clean(fresh[0]).read_text("utf8")
    require(result.endswith("PASS "+JOB+"\n") and "Private runtime" in result,"Private runtime launch")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    opt=parser.add_mutually_exclusive_group(required=True)
    opt.add_argument("--build",action="store_true")
    opt.add_argument("--check",action="store_true")
    args=parser.parse_args()
    require(__debug__ and "runtime-"+lab.VERSION in sys.executable,"Use the private runtime and enabled assertions")
    root=store.safe_local(store.mkdir(ROOT))
    if args.check:
        lines=file_check(FINAL)
        launch(FINAL)
        print(*lines,"PASS final entry / "+JOB,sep="\n")
        return
    require(not FINAL.exists(),"The local handoff folder already exists. Use --check.")
    # Build at exactly the same nesting depth as FINAL for the launcher.
    with tempfile.TemporaryDirectory(dir=root,prefix=".kit-") as work:
        stage=Path(work)
        for name,src in copies().items():
            target=stage/name
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(store.clean(src),target)
        lines=file_check(stage)
        print(*lines,sep="\n",flush=True)
        report=launch(stage)
        (stage/"evidence/studio-launch.txt").write_text(report,"utf8")
        lines.append(units(stage))
        with tempfile.TemporaryDirectory(dir=root) as clean:
            msg,record=mt.run_pipeline(store.Library(Path(clean)/"Library"),"check")
            lines.append("PASS Studio release check / "+JOB)
        lines.append("This check is local. No SD operations or camera shots.")
        (stage/"evidence/acceptance.txt").write_text("\n".join(lines)+"\n","utf8")
        require(not FINAL.exists(),"Another build was already published")
        stage.rename(FINAL)
    print(*lines[4:],str(FINAL),sep="\n")


if __name__=="__main__":
    main()
