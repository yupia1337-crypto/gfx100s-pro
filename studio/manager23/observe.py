"""GFX PRO 0.23.07 log reader · local manager backend, no GUI or device discovery."""
from datetime import datetime
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

HERE = Path(__file__).resolve().parent
MEDIA = frozenset("JPG JPEG RAF PNG TIF TIFF HIF HEIF HEIC DNG MOV MP4 M4V AVI".split())
_VER = r"([0-9]+\.[0-9]{2}\.[0-9]{2})"


def _load(name):
    spec = spec_from_file_location("_manager23_" + name, HERE / f"observe_{name}.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _redirect(p):
    try:
        attrs = p.lstat()
    except FileNotFoundError:
        return False
    return (stat.S_ISLNK(attrs.st_mode) or
            bool(getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _path(path, *, output=False):
    if not os.fspath(path):
        raise ValueError("请指定本机路径")
    p = Path(path)
    if ".." in p.parts or p.drive.startswith("\\") or (p.drive and not p.root):
        raise ValueError("只支持本地完整路径，不接受网络或上级跳转")
    p = p.absolute()
    if os.name == "nt":
        import ctypes
        if p.drive.startswith("\\") or any(":" in s for s in p.parts[1:]):
            raise ValueError("路径不可用")
        # Check just the supplied volume, never enumerate drives.
        drive = ctypes.windll.kernel32.GetDriveTypeW(p.anchor)
        if drive not in (2, 3) or (output and drive != 3):
            raise ValueError("仅可从本地读取，导入或报告请选择电脑固定盘")
    if any(_redirect(part) for part in (*reversed(p.parents), p)):
        raise ValueError("路径含重定向或链接，已跳过")
    return p


def _directory(path):
    p = _path(path)
    if not p.is_dir():
        raise ValueError("未找到指定目录")
    return p


def _folder(p):
    return not _redirect(p) and p.is_dir()


def _file(p):
    return not _redirect(p) and p.is_file()


def _source(root):
    """Accept both a release folder and the card layout it explicitly contains."""
    p = _directory(root)
    if (_file(p/"verification.txt") and _folder(p/"card")
            and not any((p/n).exists() for n in ("FFINIT.BIN", "DCIM", "GFXLOG"))):
        return p/"card"
    return p


def card_info(root):
    """Version declarations only. No executable, photo or auxiliary log payload inspection."""
    p = _source(root)
    notes, found = [], {}
    headers = [p]
    if p.name.lower() == "card":
        headers.append(p.parent)
    for folder in headers:
        for name in ("version.txt", "verification.txt"):
            path = folder/name
            if not _file(path):
                continue
            try:
                with path.open("rb") as stream:
                    line = stream.readline(512).decode("utf-8-sig").strip()
            except (OSError, UnicodeError):
                notes.append(f"无法读取 {name} 版本声明")
                continue
            if name == "version.txt":
                m = re.fullmatch(r"(?:GFX PRO )?" + _VER, line)
            else:
                m = re.fullmatch(r"GFX PRO " + _VER + r"(?:\s+\|.*)?", line)
            if m:
                found[str(path)] = m[1]
    versions = set(found.values())
    version = next(iter(versions)) if len(versions) == 1 else None
    if not versions:
        notes.append("未发现明确版本声明，版本未知。日志协议版本不代表机身版本。")
    elif len(versions) > 1:
        notes.append("版本声明冲突，版本未知。")
    pair = [n for n in ("FFINIT.BIN", "FFBOOT.BIN") if _file(p/n) and (p/n).stat().st_size]
    if len(pair) == 1:
        notes.append("启动双文件不齐。")
    lut = p/"LUTS"
    count = sum(1 for f in lut.iterdir() if f.suffix.upper() in (".CUB", ".CUBE")
                and _file(f)) if _folder(lut) else 0
    logs = p if p.name.upper() == "GFXLOG" else p/"GFXLOG"
    return dict(root=str(p), version=version, version_source="、".join(found) if version else "",
                declarations=found, has_boot=len(pair) == 2, has_logs=_folder(logs),
                has_wallpaper=_file(p/"GFXWALL.BIN"), lut_count=count, warnings=notes)


def _index(root, limit):
    if type(limit) is not int or not 1 <= limit <= 100000:
        raise ValueError("索引上限须为 1 至 100000")
    base = _source(root)
    dcim = base/"DCIM"
    if _redirect(dcim):
        raise ValueError("DCIM 为重定向路径，未扫描")
    if dcim.is_dir():
        base = dcim
    elif base == Path(base.anchor) or _file(base/"FFINIT.BIN") or base.name.upper() == "GFXLOG":
        return [], []
    pending, items, notices = [base], [], []
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as files:
                for entry in files:
                    path = Path(entry.path)
                    if entry.name.startswith(".") or entry.name.upper() in (
                            "GFXBACK", "GFXLOG", "LUTS", "$RECYCLE.BIN", "SYSTEM VOLUME INFORMATION"):
                        continue
                    try:
                        if _redirect(path):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(path)
                            continue
                        kind = path.suffix[1:].upper()
                        if kind not in MEDIA or not entry.is_file(follow_symlinks=False):
                            continue
                        s = entry.stat(follow_symlinks=False)
                        if not s.st_size:
                            continue
                        modified = datetime.fromtimestamp(s.st_mtime).isoformat(" ", "seconds")
                        items.append(dict(path=str(path), name=entry.name, folder=folder.name,
                                          kind=kind, size=s.st_size, mtime=s.st_mtime, modified=modified))
                    except (OSError, OverflowError, ValueError):
                        notices.append(f"无法索引 {path.name}")
                    if len(items) >= limit:
                        notices.append(f"已达索引上限 {limit} 项，可指定更小的目录")
                        pending.clear()
                        break
        except OSError:
            notices.append(f"无法打开目录 {folder.name}")
    items.sort(key=lambda item: (-item["mtime"], item["path"]))
    return items, notices


def index_media(root, limit=5000):
    return _index(root, limit)[0]


def _publish(path, writer):
    """Publish only a complete new file. Neither path overwrites an existing name."""
    path = _path(path, output=True)
    if path.exists():
        raise FileExistsError(f"已有同名文件 {path.name}")
    path.parent.mkdir(exist_ok=True, parents=True)
    _path(path.parent, output=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".gfx-", suffix=".part", delete=False)
    part = Path(tmp.name)
    try:
        with tmp as dst:
            writer(dst)
            dst.flush()
            os.fsync(dst.fileno())
        if os.name == "nt":
            os.rename(part, path)  # Windows refuses an existing destination.
        else:
            os.link(part, path)
    finally:
        part.unlink(missing_ok=True)
    return str(path)


def _copy(source, target):
    with source.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or not before.st_size:
            raise ValueError("文件为空或尚未写完")
        shutil.copyfileobj(stream, target, length=1024*1024)
        after = os.fstat(stream.fileno())
        if (target.tell() != before.st_size or after.st_size != before.st_size
                or after.st_mtime_ns != before.st_mtime_ns):
            raise ValueError("复制时源文件发生变化")


def import_media(paths, destination):
    folder = _path(destination, output=True)
    if isinstance(paths, (str, os.PathLike)):
        paths = [paths]
    copied, skipped, warnings = [], [], []
    for path in paths:
        try:
            src = _path(path)
            if src.suffix[1:].upper() not in MEDIA or not _file(src):
                raise ValueError("未找到可导入的影像")
            if src.parent == folder:
                raise ValueError("目录与源文件相同")
            copied.append(_publish(folder/src.name, lambda dst: _copy(src, dst)))
        except (OSError, ValueError) as exc:
            skipped.append(str(path))
            warnings.append(f"跳过 {Path(path).name}，{exc}")
    return dict(copied=copied, skipped=skipped, warnings=warnings)


_logs = _load("logs")
_images = _load("images")
_report = _load("report")
analyze_pages = _logs.analyze_pages
decode_event = _logs.decode_event
shoulder = _logs.shoulder


def read_logs(root):
    p = _source(root)
    if p.name.upper() != "GFXLOG" and (p/"GFXLOG").exists():
        p = _directory(p/"GFXLOG")
    return _logs.read(p, _file)


# Keep the field22 folder reader name for callers that switch only the import.
analyze = read_logs


def photo_info(path):
    return _images.photo_info(_path(path))


def compare(reference, candidate, roi=None):
    return _images.compare(_path(reference), _path(candidate), roi)


def export_report(path, data):
    out = _path(path, output=True)
    if out.suffix.lower() not in (".html", ".txt", ".md"):
        raise ValueError("报告请使用 .html、.txt 或 .md")
    text = _report.render(data, out.suffix.lower() == ".html")
    return _publish(out, lambda dst: dst.write(text.encode("utf-8")))


def scan(root, limit=5000):
    p = _source(root)
    card = card_info(p)
    media, warnings = _index(p, limit)
    logs = read_logs(p)
    return dict(root=str(p), card=card, media=media, logs=logs,
                warnings=card["warnings"] + warnings + logs["warnings"])
