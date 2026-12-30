"""GFX100S WPD adapter. Only the receiver's USB worker imports Windows COM."""
from pathlib import Path, PurePosixPath
import json
import os
import re
import sys
import time

CAMERA = re.compile(r"(?:FUJIFILM[ \-]+)?GFX[ \-]?100S(?: \((?:MTP|PTP|USB)\))?", re.I)
SLOT = re.compile(r"(?:SLOT|卡槽|插槽|存储卡插槽|存储卡)[ _-]*([12])", re.I)
DCF = re.compile(r"([1-9][0-9]{2})[a-zA-Z0-9_]{5}")
JPEG = (".jpg", ".jpeg")
RAW = ".raf"
LOG = re.compile(r"(GP|BB)(\d{6})\.CSV", re.I | re.ASCII)


def log_kind(name):
    m = LOG.fullmatch(name)
    if m and 1 <= int(m[2]) <= (8192 if m[1].upper()=="GP" else 1024):
        return m[1].upper()
    return ""


def allowed(name, raw):
    return (bool(name) and len(name) <= 190 and not re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
            and not (hasattr(os.path, "isreserved") and os.path.isreserved(name))
            and PurePosixPath(name).suffix.lower() in (JPEG + (RAW,) if raw else JPEG))


def items(folder):
    collection = folder.Items()
    count = int(collection.Count)
    if not 0 <= count <= 100000:
        raise OSError("设备目录未就绪")
    for i in range(count):
        item = collection.Item(i)
        if item is None:
            raise OSError("设备目录正在变化")
        yield item
    if int(collection.Count) != count:
        raise OSError("设备目录正在变化")


def prop(item, key):
    try:
        return item.ExtendedProperty(key)
    except Exception:
        return None


def describe(item, folder, raw):
    display = str(item.Name)
    predicate = log_kind if folder.split("/")[-1].upper() == "GFXLOG" else lambda n: allowed(n, raw)
    name = display if predicate(display) else str(prop(item, "System.FileName") or "")
    if not predicate(name):
        name = display + str(prop(item, "System.FileExtension") or "")
    if not predicate(name):
        return None
    size = int(prop(item, "System.Size") or item.Size or 0)
    if not 0 < size <= 2**31-1:
        return None
    stamp = prop(item, "System.DateModified")
    if not stamp:
        try:
            stamp = item.ModifyDate
        except Exception:
            stamp = None
    stamp = stamp.strftime("%Y-%m-%dT%H:%M:%S") if hasattr(stamp, "strftime") else str(stamp or "")
    return dict(path=folder+"/"+name, size=size, modified=stamp)


def enumerate_camera(shell, raw=False, logs_enabled=True):
    """Only descend through one identified virtual camera, explicit slots and DCIM."""
    cameras = [i for i in items(shell.NameSpace(17))
               if CAMERA.fullmatch(str(i.Name).strip()) and i.IsFolder and not i.IsFileSystem]
    if not cameras:
        return {}
    if len(cameras) != 1:
        raise OSError("发现多台 GFX100S，暂停 USB 收片，请只连接一台")
    slots = {}

    def logs(child, prefix, slot):
        # An optional folder may be filtered or unreadable even if DCIM works.
        if not logs_enabled:
            return
        try:
            files = {"GP": {}, "BB": {}}
            for file in items(child.GetFolder):
                if file.IsFolder or not str(file.Name).upper().startswith(("GP","BB")):
                    continue
                name = str(file.Name).upper()
                kind = log_kind(name) or log_kind(name+".CSV")
                if kind:
                    files[kind][name] = file
            for group in files.values():
                for name in sorted(group)[-16:]:
                    file = group[name]
                    data = describe(file, prefix+"GFXLOG", False)
                    if data and data["size"] <= 1024:
                        slots.setdefault(slot, {})[data["path"]] = data,file
        except Exception:
            pass

    def find_slots(device, prefix=""):
        for child in items(device):
            if not child.IsFolder:
                continue
            name = str(child.Name).strip()
            if not name or name in (".", "..") or re.search(r"[\\/\x00-\x1f]", name):
                continue
            match = SLOT.fullmatch(name)
            if name.upper() == "GFXLOG":
                logs(child, prefix, "0")
            elif match:
                number = match[1]
                dcim_seen = False
                for dcim in items(child.GetFolder):
                    if dcim.IsFolder and str(dcim.Name).upper() == "GFXLOG":
                        logs(dcim, prefix+name+"/", number)
                        continue
                    if not dcim.IsFolder or str(dcim.Name).upper() != "DCIM":
                        continue
                    if dcim_seen:
                        raise OSError("设备返回了重复的卡槽目录，暂不收片")
                    dcim_seen = True
                    photos = slots.setdefault(number, {})
                    for dcf in items(dcim.GetFolder):
                        if not dcf.IsFolder or not DCF.fullmatch(str(dcf.Name)):
                            continue
                        path = prefix+name+"/DCIM/"+str(dcf.Name)
                        for file in items(dcf.GetFolder):
                            if file.IsFolder:
                                continue
                            data = describe(file, path, raw)
                            if data:
                                if data["path"] in photos:
                                    raise OSError("同一目录返回重名照片")
                                photos[data["path"]] = (data, file)
            elif not prefix and not child.IsFileSystem:
                # English and localized 'External Memory' storage names.
                find_slots(child.GetFolder, name+"/")
    find_slots(cameras[0].GetFolder)
    if not slots:
        raise OSError("GFX100S 已连接，等待可见的 SLOT 1 或 SLOT 2 中的 DCIM")
    return slots


def open_stream(item):
    import pythoncom
    from win32com.shell import shell
    try:
        pidl = shell.SHGetIDListFromObject(item._oleobj_)
        file = shell.SHCreateItemFromIDList(pidl, shell.IID_IShellItem)
    except Exception:
        path = str(item.Path)
        if not path.startswith("::"):
            raise
        file = shell.SHCreateItemFromParsingName(path, None, shell.IID_IShellItem)
    ctx = pythoncom.CreateBindCtx(0)
    ctx.SetBindOptions(dict(Flags=0, Mode=0, TickCountDeadline=0))  # STGM_READ
    return file.BindToHandler(ctx, shell.BHID_Stream, pythoncom.IID_IStream)


def stream_to(stream, path, size):
    with path.open("xb") as out:
        left = size
        while left:
            block = stream.Read(min(left, 1024*1024))
            if not block or len(block) > left:
                raise OSError("USB 返回的照片长度不足")
            out.write(block)
            left -= len(block)
        if stream.Read(1):
            raise OSError("USB 照片仍在变化")
        out.flush()
        os.fsync(out.fileno())


def shell_copy(shell, item, path, size):
    # CopyHere may return before the write finishes. Only use a private,
    # empty PC folder. Never supply a destination inside the device.
    incoming = path.parent/(path.name+".copy")
    incoming.mkdir()
    target = shell.NameSpace(str(incoming))
    if target is None:
        raise OSError("无法打开本机接收目录")
    target.CopyHere(item, 0x614)  # silent, no confirmation/mkdir prompt/error UI
    deadline = time.monotonic()+80
    stable = 0
    while time.monotonic() < deadline:
        time.sleep(.35)
        candidates = list(incoming.iterdir())
        if len(candidates) == 1:
            f = candidates[0]
            if (not f.is_symlink() and f.is_file() and f.stat().st_size == size
                    and f.suffix.lower() == path.suffix.lower()):
                stable += 1
                if stable >= 3:
                    try:
                        # A reader which denies write-sharing must succeed first.
                        import win32file as wf
                        handle = wf.CreateFile(str(f), wf.GENERIC_READ, wf.FILE_SHARE_READ,
                                               None, wf.OPEN_EXISTING, 0, None)
                        handle.Close()
                        f.rename(path)
                        return
                    except (OSError, wf.error):
                        continue
                continue
        stable = 0
    raise OSError("USB 复制未完成")


def receive(shell, slots, slot, expected, path):
    data, item = slots[slot][expected["path"]]
    if data != expected:
        raise OSError("源照片已变化")
    try:
        stream = open_stream(item)
    except Exception:
        # A few WPD providers implement shell transfers only.
        shell_copy(shell, item, path, data["size"])
    else:
        stream_to(stream, path, data["size"])
    if describe(item, data["path"].rsplit("/", 1)[0], True) != data:
        raise OSError("传输期间源照片发生变化")


def worker(request):
    from win32com.client import Dispatch
    shell = Dispatch("Shell.Application")
    slots = enumerate_camera(shell, request["raw"], request["logs"])
    if "batch" not in request:
        return {"slots": {slot:[info for info, _ in files.values()] for slot,files in slots.items()}}
    # Only the local receiver creates this private empty transfer directory.
    work = Path(request["work"])
    if (not work.is_absolute() or work.resolve(strict=True) != work
            or not work.name.startswith("usb-batch-") or any(work.iterdir())):
        raise ValueError("接收目录不符合要求")
    results = []
    for i, (slot, photo) in enumerate(request["batch"]):
        part = work/(str(i)+PurePosixPath(photo["path"]).suffix.lower())
        try:
            receive(shell, slots, slot, photo, part)
            results.append(True)
        except Exception:
            results.append(False)
    return {"received": results}


if __name__ == "__main__":
    try:
        result = worker(json.load(sys.stdin))
    except OSError as exc:
        result = {"error": str(exc)}
    except ImportError:
        result = {"error": "USB 需要 Python 3.14 的 pywin32，仍可监控本地目录"}
    except Exception:
        result = {"error": "USB 设备忙或连接已改变，稍后重连"}
    print(json.dumps(result, ensure_ascii=True))
