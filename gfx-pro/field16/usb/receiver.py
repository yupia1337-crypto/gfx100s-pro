"""GFX PRO 0.16.00 desktop receiver. Source files are read only."""
import argparse
from contextlib import contextmanager
from datetime import datetime
from importlib import util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

from PIL import Image
import shell_reader as usb

VERSION = "0.16.00"
Image.MAX_IMAGE_PIXELS = 120_000_000
HERE = Path(__file__).resolve().parent
REPORT = HERE.parent/"analysis/report.py"
GP_BRIDGE = HERE.parent/"bridge_gp.py"
GP_HEADER = ("version,origin,sequence,dropped,tick10,folder,number,kind,route,lut,"
             "lut_source,film,touch,hdf,filename,write_lost")
BB_HEADER = "version,origin,session,block,count,seq,tick10,kind,a,b,lost"
MAX_NEW = 32
CHUNK = 1024*1024
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def plain(path, folder=False):
    return (not path.is_symlink() and not path.is_junction()
            and (path.is_dir() if folder else path.is_file()))


def local_path(path):
    p = Path(os.path.abspath(path))
    if os.name == "nt":
        import ctypes
        if len(p.drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(p.anchor) != 3:
            raise ValueError("收片和报告目录必须位于本机固定磁盘")
    if p.resolve() != p or any(x.is_symlink() or x.is_junction() for x in (p, *p.parents)):
        raise ValueError("不接受链接目录")
    return p


def local_entry(root, p):
    stat = p.stat()
    seconds, ns = divmod(stat.st_mtime_ns, 10**9)
    modified = datetime.fromtimestamp(seconds).isoformat()+f".{ns:09d}"
    return dict(path=p.relative_to(root).as_posix(), size=stat.st_size, modified=modified)


def local_scan(root, raw, logs_enabled=True):
    if not plain(root, True) or root.resolve() != root:
        raise OSError("本地联机目录暂不可用")
    found = []
    def failed(error):
        raise error
    for base, dirs, files in root.walk(on_error=failed):
        dirs[:] = [d for d in dirs if d.upper() != "GFXLOG" and not d.startswith(".")
                   and plain(base/d, True)]
        for name in files:
            if usb.allowed(name, raw) and not name.startswith(".") and plain(base/name):
                entry = local_entry(root, base/name)
                if 0 < entry["size"] <= 2**31-1:
                    found.append(entry)
    logs = root/"GFXLOG"
    try:
        if logs_enabled and plain(logs, True):
            paths = sorted((p for p in logs.iterdir() if usb.log_kind(p.name) and plain(p)),
                           key=lambda p: p.name.upper())
            for kind in ("GP","BB"):
                for path in [p for p in paths if usb.log_kind(p.name)==kind][-16:]:
                    row = local_entry(root, path)
                    if 0 < row["size"] <= 1024:
                        found.append(row)
    except OSError:
        pass
    return {"local": found}


def local_copy(root, entry, part):
    src = root/entry["path"]
    if (not src.is_relative_to(root) or not plain(src) or src.resolve() != src
            or local_entry(root, src) != entry):
        raise OSError("联机文件已改变")
    with part.open("xb") as out:
        if os.name == "nt":
            import win32file as wf
            # A still-open writer must release the file before we read it.
            try:
                f = wf.CreateFile(str(src), wf.GENERIC_READ, wf.FILE_SHARE_READ,
                                  None, wf.OPEN_EXISTING, wf.FILE_FLAG_SEQUENTIAL_SCAN, None)
                try:
                    left = entry["size"]
                    while left:
                        _, data = wf.ReadFile(f, min(left, CHUNK))
                        if not data:
                            raise OSError("联机文件仍未写完")
                        left -= len(data)
                        out.write(data)
                finally:
                    f.Close()
            except wf.error as exc:
                raise OSError("联机软件还在写入或暂不可读") from exc
        else:
            with src.open("rb") as f:
                shutil.copyfileobj(f, out, CHUNK)
        out.flush()
        os.fsync(out.fileno())
    if local_entry(root, src) != entry:
        raise OSError("联机文件仍在变化")


def usb_call(raw, batch=None, work=None, logs_enabled=True):
    request = {"raw": raw, "logs": logs_enabled}
    if batch is not None:
        request.update(batch=batch, work=str(work))
    # Fresh COM apartment per pass. A stalled provider cannot hold the watcher forever.
    try:
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE/"shell_reader.py")],
                              input=json.dumps(request), capture_output=True, encoding="utf8",
                              timeout=120 if batch else 45, check=True, creationflags=HIDDEN)
        result = json.loads(proc.stdout)
    except (subprocess.SubprocessError, ValueError) as exc:
        raise OSError("USB 暂未响应，稍后重新发现设备") from exc
    if "error" in result:
        raise OSError(result["error"])
    return result["received" if batch is not None else "slots"]


def inspect(part, entry):
    if not plain(part) or part.stat().st_size != entry["size"]:
        raise OSError("照片长度未稳定")
    if part.suffix.lower() in usb.JPEG:
        with Image.open(part, formats=["JPEG"]) as im:
            if im.width*im.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("JPEG 超过 1.2 亿像素上限")
            im.draft("RGB", (1024, 1024))
            im.load()  # Force scan data decoding, not just header verification.
    elif part.suffix.lower() == ".csv":
        rows = part.read_text("ascii").splitlines()
        kind = usb.log_kind(PurePosixPath(entry["path"]).name)
        expected = GP_HEADER if kind == "GP" else BB_HEADER
        if (len(rows) < 2 or rows[0] != expected or entry["size"] > 1024
                or any(row.count(",") != expected.count(",") for row in rows[1:])):
            raise ValueError(kind+" 格式或长度异常")
        if kind == "BB":
            footer = rows[-1].split(",")
            if (footer[7] != "16" or int(footer[4]) != len(rows)-2
                    or any(r.split(",")[2:5] != footer[2:5] for r in rows[1:-1])):
                raise ValueError("BB 页尚未完整")
    elif part.suffix.lower() != usb.RAW:
        raise ValueError("文件类型无法识别")


def photo_key(source, entry):
    path = entry["path"].casefold()
    if source.startswith("usb:"):
        path = path.partition("/dcim/")[2] or path
    return (source, path, entry["size"], entry["modified"])


def write_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as file:
        tmp = Path(file.name)
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, path)


def export_gp(session):
    """Import only the project's sibling, never a module from the image folder."""
    if not plain(GP_BRIDGE) or GP_BRIDGE.resolve(strict=True) != GP_BRIDGE:
        raise FileNotFoundError("尚未安装 field16/bridge_gp.py")
    spec = util.spec_from_file_location("_gfx16_receiver_bridge_gp", GP_BRIDGE)
    if spec is None or spec.loader is None:
        raise ImportError("无法加载 GP 副本工具")
    mod = util.module_from_spec(spec)
    old_path = sys.path[:]
    sys.path.insert(0, str(GP_BRIDGE.parent))
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
        return mod.export_session(session)
    finally:
        sys.path[:] = old_path
        sys.modules.pop(spec.name, None)


@contextmanager
def exclusive(path):
    with path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise OSError("此收片目录已有监控进程，请保留原窗口") from exc
        yield


class Receiver:
    def __init__(self, args, session, db):
        self.args, self.session, self.db = args, session, db
        self.photos, self.gp = session/"photos", session/"GFXLOG"
        self.photos.mkdir()
        self.gp.mkdir()
        self.manifest = dict(version=VERSION, files=[], logs=[])
        self.status = {}
        self.stable, self.logged, self.attempts = {}, set(), {}
        self.startup = {}
        self.first = set()
        self.report_due = False
        self.jpeg_count = 0
        self.blocked = False
        self.queue = {}
        db.executescript("""
            CREATE TABLE IF NOT EXISTS sources (source TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS seen (
                source TEXT, path TEXT, size INTEGER, modified TEXT, saved INTEGER,
                PRIMARY KEY(source,path,size,modified)
            ) WITHOUT ROWID;
        """)
        self.save()

    def save(self):
        write_json(self.session/"manifest.json", self.manifest)

    def say(self, key, message):
        if self.status.get(key) == message:
            return
        self.status[key] = message
        line = f"[{datetime.now():%H:%M:%S}] {message}"
        print(line, flush=True)
        with (self.session/"收片记录.txt").open("a", encoding="utf-8") as log:
            log.write(line+"\n")

    def source(self, slot):
        return "local:"+str(self.args.local).casefold() if slot == "local" else "usb:"+slot

    def plan(self, family, groups):
        """Baseline a newly visible slot separately. Reuse successful imports across reconnects."""
        if family == "usb":
            # Some WPD providers show an empty/partial DCIM while connecting.
            # Do not take that first listing as a new slot's baseline.
            for slot in list(self.startup):
                if slot not in groups:
                    self.startup.pop(slot)
            usable = {}
            for slot, rows in groups.items():
                known = self.db.execute("SELECT 1 FROM sources WHERE source=?", (self.source(slot),)).fetchone()
                keys = {(r["path"],r["size"],r["modified"]) for r in rows
                        if not r["path"].lower().endswith(".csv")}
                if (not known and not self.args.latest and slot != "0"
                        and self.startup.get(slot) != keys):
                    self.startup[slot] = keys
                    self.say("wait"+slot, f"槽 {slot}　正在确认首次目录")
                    continue
                self.startup.pop(slot, None)
                usable[slot] = rows
            groups = usable
        latest = self.args.latest if family not in self.first else 0
        photos, logs = [], {"GP": [], "BB": []}
        for slot, rows in groups.items():
            for entry in rows:
                name = PurePosixPath(entry["path"]).name
                kind = usb.log_kind(name)
                if kind:
                    logs[kind].append((slot,entry))
                elif usb.allowed(name, self.args.raw):
                    photos.append((slot,entry))
        if photos or family == "local" or not latest:
            self.first.add(family)
        photos.sort(key=lambda pair:(pair[1]["modified"], pair[1]["path"].casefold(), pair[0]))
        latest_keys = set()
        if latest:
            jpegs = [(s,e) for s,e in photos if e["path"].lower().endswith(usb.JPEG)]
            selected = (jpegs or photos)[-latest:]
            latest_keys = {(s,e["path"]) for s,e in selected}
            if self.args.raw:
                stems = {(s,str(PurePosixPath(e["path"]).with_suffix("")).casefold()) for s,e in selected}
                latest_keys.update((s,e["path"]) for s,e in photos if e["path"].lower().endswith(usb.RAW)
                                   and (s,str(PurePosixPath(e["path"]).with_suffix("")).casefold()) in stems)
        ready, visible = [], set()
        for slot in groups:
            source = self.source(slot)
            entries = [(s,e) for s,e in photos if s == slot]
            if slot != "local" and not entries and groups[slot]:
                # A GP-only root is not proof of access to that slot's DCIM.
                continue
            new = not self.db.execute("SELECT 1 FROM sources WHERE source=?", (source,)).fetchone()
            new_raw = self.args.raw and not self.db.execute(
                "SELECT 1 FROM sources WHERE source=?", (source+"|raw",)).fetchone()
            seen = {(source,p,n,t):v for p,n,t,v in self.db.execute(
                "SELECT path,size,modified,saved FROM seen WHERE source=?", (source,))}
            pending, skip, picked = [], [], []
            for s, e in entries:
                key = photo_key(source, e)
                chosen = (s, e["path"]) in latest_keys
                if seen.get(key) == 1:
                    continue
                if chosen or seen.get(key) == 2:
                    pending.append((s,e))
                    if chosen:
                        picked.append(key)
                elif key not in seen:
                    if new or latest_keys or (new_raw and e["path"].lower().endswith(usb.RAW)):
                        skip.append(key)
                    else:
                        pending.append((s,e))
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO sources VALUES(?)", (source,))
                if new_raw:
                    self.db.execute("INSERT OR IGNORE INTO sources VALUES(?)", (source+"|raw",))
                self.db.executemany("INSERT OR IGNORE INTO seen VALUES(?,?,?,?,0)", skip)
                self.db.executemany("INSERT OR REPLACE INTO seen VALUES(?,?,?,?,2)", picked)
            label = "本地" if slot == "local" else "槽 "+slot
            if new or picked:
                self.say("baseline"+source, f"{label}　已登记旧片 {len(skip)} 份，待收 {len(pending)} 份")
            if len(pending) > MAX_NEW:
                self.blocked = True
                self.say("limit"+source, f"{label}　新增超过 {MAX_NEW} 份，暂不批量导入。请用限量入口选取最近照片。")
                continue
            ready.extend(pending)
        for files in logs.values():
            files.sort(key=lambda pair:PurePosixPath(pair[1]["path"]).name.upper())
            ready.extend((s,e) for s,e in files[-16:] if photo_key(self.source(s),e) not in self.logged)
        ready.sort(key=lambda pair:(bool(usb.log_kind(PurePosixPath(pair[1]["path"]).name)),
                                    pair[1]["modified"], pair[1]["path"].casefold()))
        eligible = []
        for slot, entry in ready:
            key = photo_key(self.source(slot), entry)
            visible.add(key)
            self.stable[key] = self.stable.get(key, 0)+1
            threshold = 3 if entry["path"].lower().endswith(usb.RAW) else 2
            if self.stable[key] >= threshold and time.monotonic() >= self.attempts.get(key, (0,0))[1]:
                eligible.append((slot,entry))
        self.queue[family] = visible
        for key in list(self.stable):
            if key[0].startswith(family+":") and key not in visible:
                del self.stable[key]
                self.attempts.pop(key, None)
        return eligible

    def commit(self, slot, entry, part):
        inspect(part, entry)
        original = PurePosixPath(entry["path"])
        source = self.source(slot)
        key = photo_key(source, entry)
        kind = usb.log_kind(original.name)
        directory = self.gp if kind else self.photos
        if not plain(directory, True) or directory.resolve() != directory:
            raise OSError("接收目录被替换")
        name = original.name.upper() if kind else original.name
        target = directory/name
        if kind and (os.path.lexists(target) or sum(r["file"].startswith(kind) for r in self.manifest["logs"]) >= 16):
            self.logged.add(key)
            self.say("log"+name, f"{kind} 重名或已达本次 16 份上限，保留已有文件，忽略 {name}")
            return
        i = 1
        while os.path.lexists(target):
            i += 1
            target = directory/f"{original.stem} ({i}){original.suffix}"
        # Both are on one volume. Windows rename fails if a collision races us.
        part.rename(target)
        dcf = usb.DCF.fullmatch(original.parent.name)
        if not dcf and slot == "local" and len(original.parts) == 1:
            dcf = usb.DCF.fullmatch(self.args.local.name)
        row = dict(file=target.name, source="local" if slot=="local" else "usb",
                   slot=int(slot) if slot in ("1","2") else None,
                   dcim=dcf[1] if dcf else None, source_path=entry["path"],
                   size=entry["size"], modified=entry["modified"],
                   received=datetime.now().isoformat(timespec="seconds"))
        self.manifest["logs" if kind else "files"].append(row)
        self.save()
        if kind:
            self.logged.add(key)
            self.report_due |= kind == "GP" and self.jpeg_count > 0
        else:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO seen VALUES(?,?,?,?,1)", key)
            if target.suffix.lower() in usb.JPEG:
                self.jpeg_count += 1
                self.report_due = True
            label = "本地" if slot == "local" else "槽 "+slot
            self.say("received", f"{label}　已收 {target.name}　共 {len(self.manifest['files'])} 份")

    def ingest(self, family, groups, transfer=usb_call):
        batch = self.plan(family, groups)
        if not batch:
            return
        # Keep an unavailable log folder from holding up a photo transaction.
        for is_log in (False, True):
            subset = [(s,e) for s,e in batch if e["path"].lower().endswith(".csv") == is_log]
            if subset:
                self.transfer(family, subset, transfer, is_log)

    def transfer(self, family, batch, transfer, is_log):
        with tempfile.TemporaryDirectory(prefix="usb-batch-", dir=self.session,
                                         ignore_cleanup_errors=True) as name:
            work = Path(name)
            if family == "usb":
                ok = transfer(self.args.raw, batch, work, is_log)
                if len(ok) != len(batch):
                    raise OSError("USB 返回批次不完整")
            for i, (slot, entry) in enumerate(batch):
                part = work/(str(i)+PurePosixPath(entry["path"]).suffix.lower())
                key = photo_key(self.source(slot), entry)
                try:
                    if family == "local":
                        local_copy(self.args.local, entry, part)
                    elif not ok[i]:
                        raise OSError("读取期间设备或文件发生变化")
                    self.commit(slot,entry,part)
                    self.queue[family].discard(key)
                except (OSError, ValueError, Image.DecompressionBombError, SyntaxError) as exc:
                    count = self.attempts.get(key,(0,0))[0]+1
                    self.attempts[key] = count, time.monotonic()+min(60, 2**min(count,6))
                    self.say(key, f"暂缓 {PurePosixPath(entry['path']).name}，将重试。{exc}")
        if self.manifest["logs"]:
            self.say("logs", f"本次已收 {len(self.manifest['logs'])} 份 GP / BB 日志")

    def analyze(self):
        if not self.report_due:
            return True
        self.report_due = False
        report = self.session/"report"
        if report.resolve() != report:
            raise OSError("报告目录被替换")
        try:
            with (self.session/"分析记录.txt").open("a", encoding="utf8") as log:
                proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(REPORT),
                                       "--input", str(self.photos), "--output", str(report)],
                                      stdout=log, stderr=subprocess.STDOUT, timeout=300,
                                      creationflags=HIDDEN)
            if proc.returncode == 0 and plain(report/"index.html") and plain(report/"report.json"):
                result = json.loads((report/"report.json").read_text("utf-8-sig"))
                counts = result["counts"]
                text = f"{self.jpeg_count} 张 JPEG　相似 {counts['similar']}　差异 {counts['different']}"
                self.status.pop("report", None)
                self.say("report", text+f"　报告 {report/'index.html'}")
                try:
                    if result.get("sources", {}).get("gp_linked", 0) > 0:
                        count = export_gp(self.session)
                        if count > 0:
                            self.say("gp-export", f"新增 GP 关联副本 {count} 份　{self.session/'gp-jpeg'}")
                        else:
                            self.say("gp-export", "未新增 GP 副本，文件可能已存在或暂不可写。原片和报告已保留。")
                except (Exception, SystemExit) as exc:
                    self.say("gp-export", f"GP 副本未完成，已保留原始收片和报告。{exc}")
                return True
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            pass
        self.say("report", "照片已保留。报告未生成，详见本次会话的分析记录.txt。")
        return False

    def poll(self):
        self.blocked = False
        failed = False
        if not self.args.usb_only:
            try:
                inventory = local_scan(self.args.local, self.args.raw, not self.args.no_logs)
                self.say("local", "本地监控中　"+str(self.args.local))
                self.ingest("local", inventory)
            except OSError as exc:
                failed = True
                self.say("local", "本地暂不可读，将重试。"+str(exc))
        if not self.args.no_usb:
            try:
                inventory = usb_call(self.args.raw, logs_enabled=not self.args.no_logs)
                if inventory:
                    labels = ["槽 "+s for s in sorted(inventory) if s != "0"]
                    self.say("usb", "GFX100S 已连接　可见 "+("、".join(labels) or "GFXLOG"))
                else:
                    self.say("usb", "等待 GFX100S USB 读卡器连接，断开后自动重连")
                self.ingest("usb", inventory)
            except OSError as exc:
                failed = True
                self.say("usb", "USB 暂停，将自动重连。"+str(exc))
                self.plan("usb", {})
        return not failed

    def run(self):
        self.say("session", "本次会话　"+str(self.session))
        self.say("policy", f"首批限收最近 {self.args.latest} 张，随后只收新增照片"
                 if self.args.latest else "首次连接只登记原有照片，随后自动收片")
        if not self.args.once:
            self.say("stop", "保持本窗口运行。收片完成后按 Ctrl+C 结束监控。")
        passes = 0
        while True:
            success = self.poll()
            passes += 1
            pending = any(self.queue.values())
            if self.args.once:
                if (passes >= (3 if self.args.raw else 2) and not pending) or passes >= 4:
                    good = self.analyze()
                    if self.args.latest and not self.manifest["files"]:
                        self.say("empty", "未收取到可用的新照片")
                        return 1
                    if pending:
                        self.say("wait", "仍有文件未稳定或未成功收取，未将残件交给分析")
                    return int(not good or not success or pending or self.blocked)
            else:
                self.analyze()
            time.sleep(self.args.poll)


def arguments(argv=None):
    ap = argparse.ArgumentParser(description="GFX PRO 0.16.00 · USB 读卡及本地联机目录自动收片")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--usb-only", action="store_true", help="只监控 USB")
    mode.add_argument("--no-usb", action="store_true", help="只监控本地，完全不调用 USB 接口")
    ap.add_argument("--local", type=Path, help="联机软件输出目录，默认本工具旁的收片箱")
    ap.add_argument("--output", type=Path, help="直接指定新的空会话目录")
    ap.add_argument("--state-dir", type=Path, help="跨会话共用的本地去重记录目录")
    ap.add_argument("--latest", type=int, default=0, help="启动时额外收取最新 1～16 张，默认 0")
    ap.add_argument("--raw", action="store_true", help="除 JPEG 外同时接收 RAF")
    ap.add_argument("--no-logs", action="store_true", help="不收取 GP 或 BB 日志")
    ap.add_argument("--once", action="store_true", help="收一批稳定文件，生成报告后退出")
    ap.add_argument("--poll", type=float, default=2., help="扫描间隔秒数，默认 2 秒")
    args = ap.parse_args(argv)
    if not 0 <= args.latest <= 16 or not 1 <= args.poll <= 120:
        ap.error("最近照片限 0～16 张，轮询间隔限 1～120 秒")
    if args.usb_only and args.local:
        ap.error("只监控 USB 时无需本地目录")
    return args


def main(argv=None):
    args = arguments(argv)
    inbox = local_path(args.local or HERE/"收片箱")
    session = local_path(args.output or HERE/"sessions"/datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    home = local_path(args.state_dir) if args.state_dir else (session if args.output else session.parent)
    if not args.usb_only:
        if (session.is_relative_to(inbox) or inbox.is_relative_to(session)
                or home.is_relative_to(inbox) or inbox.is_relative_to(home)):
            raise ValueError("会话目录和联机来源必须彼此独立")
        if not args.local:
            inbox.mkdir(exist_ok=True)
        if not plain(inbox, True):
            raise ValueError("指定的本地联机目录不存在，请先检查路径")
        args.local = inbox
    session.mkdir(parents=True, exist_ok=bool(args.output))
    if any(session.iterdir()):
        raise ValueError("会话目录须为空，已保留现有文件")
    home.mkdir(parents=True, exist_ok=True)
    lock, state = home/".receiver.lock", home/".receiver.sqlite3"
    if any(p.is_symlink() or p.is_junction() for p in (lock,state)):
        raise ValueError("状态文件不能指向外部路径")
    with exclusive(lock):
        db = sqlite3.connect(state)
        try:
            return Receiver(args, session, db).run()
        finally:
            db.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n收片已停止，已接收的文件和记录保留。")
    except (OSError, ValueError, sqlite3.Error) as exc:
        print("未能继续收片。"+str(exc), file=sys.stderr)
        raise SystemExit(1)
