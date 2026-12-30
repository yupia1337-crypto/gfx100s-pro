"""Append-only local experiment ledger shared by the console, CLI and pipeline."""
from __future__ import annotations
import argparse
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3

HERE = Path(__file__).resolve().parent
PRO = HERE.parent
ROOT = PRO / "history" / "experiments"
VERSION = "0.18.00"
SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, recorded TEXT NOT NULL, version TEXT NOT NULL, kind TEXT NOT NULL,
 session TEXT NOT NULL, outcome TEXT NOT NULL, scenario TEXT NOT NULL,
 film TEXT NOT NULL, mode TEXT NOT NULL, level TEXT NOT NULL,
 note TEXT NOT NULL, evidence TEXT NOT NULL, details TEXT NOT NULL, import_id TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS by_trial ON events(kind,film,mode,level,outcome);
CREATE INDEX IF NOT EXISTS by_session ON events(session,id);
CREATE TRIGGER IF NOT EXISTS events_keep BEFORE DELETE ON events BEGIN
 SELECT RAISE(ABORT,'Retain original experiment'); END;
CREATE TRIGGER IF NOT EXISTS events_fixed BEFORE UPDATE ON events BEGIN
 SELECT RAISE(ABORT,'Append corrections separately'); END;
"""
# Keep field observations separate from screen measurements, event decoding and build results.
HISTORY = [
 ("0.12.00", "preview","TEST","PASS","洋红测试","机主看到取景及回放洋红。仅适用于测试色表。"),
 ("0.15.00", "preview","GOLD","PASS","CUSTOM","机主观察 Gold 有可见变化。"),
 ("0.15.00", "preview","RA / FC","FAIL","原厂列表","新增项无可见变化。"),
 ("0.15.02", "jpeg","RA / FC / W+","FAIL","确认拍照","0053～0055 均为黑白，单张对应顺序未知。"),
 ("0.15.02", "movie","1080p","PASS","起录","DSCF0058.MOV 已解码，机主确认有意试录 1080p。"),
 ("0.15.04", "preview","RA / FC","FAIL","滚动","确认后有变化，滚动时无变化。"),
 ("0.15.04", "movie","4K / OG","FAIL","起录","机主未见红点或计时，原厂 4K 基线也曾未起录。"),
 ("0.16.00", "jpeg","FC","PASS","确认拍照","0066 STD 与 0067 确认 FC 后的相机 JPEG 有明显色差。"),
 ("0.16.00", "preview","FC","FAIL","滚动","取景黑屏，移开或退出恢复。"),
 ("0.17.00", "preview","W+","FAIL","滚动","已试多个方案，确认前无变化。照片回显 SAFE，模式保留存疑。"),
 ("0.17.01", "preview","FC","FAIL","滚动","S390 试选 8 次止于阶段 3，机主未见变化。"),
 ("0.17.02", "preview","RA / FC","FAIL","滚动","S418 试选 5 次止于阶段 4，沿用前一原生底色。"),
]
def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")

def uid():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")

def encoded(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False, default=str)

class Ledger:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root/"experiments.sqlite3"
        with closing(self.open()) as conn:
            conn.executescript(SCHEMA)

    def open(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA synchronous=FULL")
        return con

    def many(self, rows):
        data = []
        for r in rows:
            if r["outcome"] not in {"PASS","FAIL","BLOCKED","INCONCLUSIVE","OBSERVED","STARTED","PENDING","PARTIAL","STOPPED"}:
                raise ValueError("未知实验结论")
            data.append((now(),r.get("version",VERSION),r["kind"],str(r.get("session","")),
                         r["outcome"],r["scenario"],str(r.get("film") or ""),str(r.get("mode") or ""),
                         str(r["level"]) if r.get("level") is not None else "",r["note"],str(r.get("evidence","")),
                         encoded(r.get("details",{})),r.get("import_id")))
        with closing(self.open()) as con, con:
            con.executemany("""INSERT INTO events(recorded,version,kind,session,outcome,scenario,
                film,mode,level,note,evidence,details,import_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(import_id) DO NOTHING""",data)
            return con.total_changes

    def add(self, **kw):
        return self.many([kw])

    def list(self, search="", limit=100, outcome=None, session=None):
        where, args = ["1"], []
        if session is not None:
            where.append("session=?")
            args.append(session)
        if outcome:
            where.append("outcome=?")
            args.append(outcome)
        for term in search.split():
            where.append("instr(lower(version||' '||kind||' '||scenario||' '||session||' '||film||' '||mode||' '||level||' '||outcome||' '||note),lower(?))>0")
            args.append(term)
        with closing(self.open()) as c:
            return [dict(r) for r in c.execute("SELECT * FROM events WHERE "+" AND ".join(where)+" ORDER BY id DESC LIMIT ?", [*args,limit])]

    def earlier(self, film, mode="", level=""):
        # An unknown historical mode is relevant, never imply that its settings were identical.
        with closing(self.open()) as c:
            rows=c.execute("""SELECT version,mode,level,note,scenario FROM events
                WHERE outcome='FAIL' AND kind IN ('preview','usb','review')
                AND (film=? OR instr(' / '||film||' / ',' / '||?||' / ')>0)
                AND (mode='' OR mode=?) AND (level='' OR level=?) ORDER BY id DESC LIMIT 4""",
                (film,film,mode,str(level)))
            return [dict(r) for r in rows]

    def seed(self):
        imports = []
        for v,k,film,outcome,test,note in HISTORY:
            paths = sorted((PRO/"history").glob("field-"+v+"*/*.md"))
            if not paths:
                continue
            p = paths[0]
            imports.append(dict(version=v,kind=k,film=film,outcome=outcome,scenario=test,note=note,
               session=p.parent.name,evidence=p,import_id="field/"+v+"/"+k+"/"+test+"/"+film,
               mode="B" if v in ("0.17.01","0.17.02") else "",
               level="100" if v in ("0.17.01","0.17.02") else ""))
        for name, note, state in [
            ("run-20261227-231006-493098","五表压缩候选未通过图像内存保护。","FAIL"),
            ("run-20261227-231756-057642","第二候选未通过固定地址检查。","FAIL"),
            ("run-20261227-232001-963180","第三候选构建与相关离线检查完成。","PASS")]:
            p=PRO/"work/0.17.03"/name/"evidence.txt"
            if p.is_file():
                imports.append(dict(version="0.17.03",kind="build",outcome=state,scenario="构建",session=name,
                   evidence=p,note=note,import_id="build/"+name))
        receipt=PRO/"history/sd-F-0.17.03-20261228-230555-514/deployment.txt"
        if receipt.is_file():
            imports.append(dict(version="0.17.03",kind="deploy",outcome="PASS",scenario="部署",session=receipt.parent.name,
                evidence=receipt,note="20 项读回，442 CSV 保留。该记录仅验收部署。",import_id="deploy/1703"))
        return self.many(imports)

    def bb(self, path, version="未标注", minimum=0):
        import box2601
        folder=box2601.archive(path)
        if folder is not None:
            observe=box2601.observe
            path=folder
        else:
            from observations import observe
            path = Path(path).resolve()
        def rows():
            for item in observe(path):
                if item.get("session",0) < minimum:
                    continue
                kind, source = item["kind"], item["source"]
                key=f'{source}/{item["session"]}/{kind}/{item["seq"]}'
                yield dict(version=item["version"] if folder is not None else version,kind="bb",session=f'{source} S{item["session"]}',
                  scenario=f'{kind} #{item["seq"]}',film=item.get("film"),mode=item.get("profile") or item.get("mode"),
                  level=item.get("level"),outcome="PARTIAL" if item.get("partial") else "OBSERVED",
                  note=str(item["reason"]),evidence=path,details=item,
                  import_id="bb/"+str(path)+"/"+key+"/"+encoded(item))
        return self.many(rows())

    def export(self):
        name=self.root/("snapshot-"+uid()+".jsonl")
        with closing(self.open()) as con, name.open("x",encoding="utf8") as out:
            for row in con.execute("select * from events order by id"):
                item = dict(row)
                item["details"]=json.loads(item["details"])
                out.write(encoded(item)+"\n")
        return name

if __name__=="__main__":
    p=argparse.ArgumentParser(description="GFX PRO 实验记录与历史检索")
    p.add_argument("--search",default="")
    p.add_argument("--logs",type=Path,help="本机 GFXBOX 或旧 GFXLOG 副本")
    p.add_argument("--version",default="未标注")
    p.add_argument("--from-session",type=int,default=0)
    p.add_argument("--export",action="store_true")
    p.add_argument("--outcome")
    args=p.parse_args()
    db=Ledger()
    db.seed()
    if args.logs: print("已导入",db.bb(args.logs,args.version,args.from_session))
    if args.export: print(db.export())
    for row in db.list(args.search,30,outcome=args.outcome):
        print(row["id"],row["version"],row["outcome"],row["scenario"],row["film"],row["mode"],row["note"])
