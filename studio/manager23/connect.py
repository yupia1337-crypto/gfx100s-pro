"""GFX PRO 0.23.01 · user-initiated device actions, no GUI or automatic probing."""
from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
PRO = HERE.parents[1] / "gfx-pro"
_operation = threading.Lock()
_hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_busy = "正在取景或传输，请先结束当前操作。"
_movies = (".mov", ".mp4", ".avi", ".m4v")
_extras = (*_movies, ".heif", ".hif", ".heic", ".dng", ".tif", ".tiff", ".png")


def _load(name, file):
    spec = spec_from_file_location("_connect23_" + name, file)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_shell = _load("wpd", PRO/"field16/usb/shell_reader.py")
_live = _load("live", PRO/"field18/live/live_source.py")
_observed = None


def _backend():
    global _observed
    if _observed is None:
        _observed = _load("observe", HERE/"observe.py")
    return _observed


def _media_name(name):
    # Apply the same Windows filename restrictions to movie and still-image suffixes.
    ext = PurePosixPath(name).suffix.lower()
    return _shell.allowed(name, True) or (ext in _extras and len(name) <= 190 and
                                         _shell.allowed(name[:-len(ext)]+".jpg", True))


_photo_description = _shell.describe


def _describe(item, folder, raw):
    """Use the field16 JPEG/RAF metadata and extend DCIM to other media."""
    info = _photo_description(item, folder, raw)
    if info is not None:
        return info
    display = str(item.Name)
    names = [display, str(_shell.prop(item, "System.FileName") or ""),
             display + str(_shell.prop(item, "System.FileExtension") or "")]
    name = next((v for v in names if _media_name(v) and PurePosixPath(v).suffix.lower() in _extras), None)
    if not name:
        return None
    # Extended System.Size is a 64-bit length. Never infer a large video's
    # length from a negative or wrapped legacy FolderItem.Size.
    size = int(_shell.prop(item, "System.Size") or item.Size or 0)
    if not 0 < size <= (1 << 63)-1:
        return None
    stamp = _shell.prop(item, "System.DateModified")
    if not stamp:
        try:
            stamp = item.ModifyDate
        except Exception:
            stamp = None
    modified = stamp.strftime("%Y-%m-%dT%H:%M:%S") if hasattr(stamp, "strftime") else str(stamp or "")
    return dict(path=folder+"/"+name, size=size, modified=modified)


# A private instance is shared by listing and the post-transfer source check.
_shell.describe = _describe


def _cameras(shell):
    return [str(i.Name).strip() for i in _shell.items(shell.NameSpace(17))
            if _shell.CAMERA.fullmatch(str(i.Name).strip()) and i.IsFolder and not i.IsFileSystem]


def _wpd_summary(names):
    status, message = (
        ("no_device", "未见 GFX100S 读卡器，请核对相机连接模式。") if not names else
        ("ready", "发现 GFX100S 的 WPD 入口。请读取目录确认可见卡槽。") if len(names) == 1 else
        ("ambiguous", "发现多台 GFX100S，请只连接一台。"))
    return dict(status=status, message=message, devices=names, available=len(names) == 1)


def _physical(devices):
    """Keep physical USB nodes only. Never return a hardware path or serial number."""
    result = []
    for d in devices:
        if not str(d.PNPDeviceID or "").upper().startswith("USB\\"):
            continue
        name = str(d.Name or "").strip()
        if not _shell.CAMERA.fullmatch(name) and not re.match(r"^FUJIFILM\b", name, re.I):
            continue
        if re.search(r"\bX\s*Webcam\b", name, re.I):
            continue
        result.append(dict(name=name, kind="USB", status=str(d.Status or "未知")))
    return result


def _removable():
    import ctypes
    api = ctypes.windll.kernel32
    mask = api.GetLogicalDrives()
    roots = (chr(65+i)+":\\" for i in range(26) if mask & (1 << i))
    return [root for root in roots if api.GetDriveTypeW(root) == 2]


def _discovery(shell):
    warnings = []
    try:
        wpd = _wpd_summary(_cameras(shell))
    except Exception:
        wpd = dict(status="unavailable", message="Windows 便携设备列表暂不可用。", devices=[], available=False)
        warnings.append(wpd["message"])
    devices = []
    try:
        from win32com.client import GetObject
        wmi = GetObject(r"winmgmts:\\.\root\cimv2")
        items = wmi.ExecQuery("SELECT Name,PNPDeviceID,Status FROM Win32_PnPEntity WHERE Present=True "
                              "AND (Name LIKE '%FUJIFILM%' OR Name LIKE '%GFX%100S%')")
        devices = _physical(items)
    except Exception:
        warnings.append("无法确认 USB 硬件连接，仍可查看便携设备和视频源。")
    return dict(devices=devices, drives=_removable(), wpd=wpd, warnings=warnings)


def _listing(status, message, slots=(), media=None, warnings=None):
    return dict(status=status, message=message, slots=sorted(slots), media=media or [], warnings=warnings or [])


def _row(slot, meta):
    rel = meta["path"]
    pieces = rel.split("/")
    if (len(pieces) not in (4, 5) or any(n in ("", ".", "..") or "\\" in n for n in pieces)
            or pieces[-3].upper() != "DCIM" or not _shell.DCF.fullmatch(pieces[-2])
            or not _media_name(pieces[-1])):
        raise ValueError("不是可导入的相机媒体路径")
    match = _shell.SLOT.fullmatch(pieces[-4])
    if (not match or match[1] != slot or type(meta["size"]) is not int
            or not 0 < meta["size"] < 1 << 63 or not isinstance(meta["modified"], str)):
        raise ValueError("卡槽、时间或文件大小无效")
    return dict(source="wpd", slot=slot, path=rel, folder=pieces[-2], name=pieces[-1],
                kind=PurePosixPath(rel).suffix[1:].upper(), size=meta["size"], modified=meta["modified"])


def _browse(shell):
    wpd = _wpd_summary(_cameras(shell))
    if not wpd["available"]:
        return _listing(wpd["status"], wpd["message"])
    slots = _shell.enumerate_camera(shell, raw=True, logs_enabled=False)
    if not slots:
        return _listing("disconnected", "相机已断开。")
    media = [_row(slot, info) for slot, files in slots.items() for info, item in files.values()]
    media.sort(key=lambda r: (r["modified"], r["path"]), reverse=True)
    return _listing("ready" if media else "empty",
                    f"槽位 {'、'.join(sorted(slots))}，可见 {len(media)} 个媒体文件。", slots, media)


def _receive(shell, work, rows):
    work = _backend()._path(work, output=True)
    if (not work.name.startswith(".gfx-wpd-") or not work.is_dir() or any(work.iterdir())
            or not 1 <= len(rows) <= 8):
        raise ValueError("接收暂存目录或批次不合规")
    slots = _shell.enumerate_camera(shell, raw=True, logs_enabled=False)
    result = []
    for i, selected in enumerate(rows):
        try:
            slot = selected["slot"]
            expected = {k: selected[k] for k in ("path", "size", "modified")}
            if _row(slot, expected) != selected or slot not in slots or expected["path"] not in slots[slot]:
                raise ValueError("已选媒体不可用")
            part = work/(str(i) + "." + selected["kind"].lower())
            _shell.receive(shell, slots, slot, expected, part)
            result.append(True)
        except Exception:
            result.append(False)
    return dict(received=result)


def _worker(request):
    from win32com.client import Dispatch
    shell = Dispatch("Shell.Application")
    if request["action"] == "probe":
        return _discovery(shell)
    if request["action"] == "list":
        return _browse(shell)
    if request["action"] == "receive":
        return _receive(shell, request["work"], request["rows"])
    raise ValueError("未知操作")


def _call(action, timeout, **data):
    """Bound Windows Shell calls in a short-lived child with a fresh COM apartment."""
    if os.name != "nt":
        raise OSError("相机目录功能需要 Windows。")
    try:
        # The desktop starts with pythonw.exe. Use its console sibling with
        # hidden pipes so COM discovery can always return structured data.
        exe=Path(sys.executable)
        if exe.name.lower()=="pythonw.exe":exe=exe.with_name("python.exe")
        proc = subprocess.run([str(exe), "-B", "-X", "utf8", str(HERE/"connect.py"), "--wpd-worker"],
                              input=json.dumps(dict(action=action, **data)), encoding="utf8",
                              capture_output=True, check=True, timeout=timeout, creationflags=_hidden)
        result = json.loads(proc.stdout)
    except subprocess.TimeoutExpired as exc:
        raise OSError("USB 操作超时，请检查连接。") from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise OSError("Windows 设备服务暂不可用。") from exc
    if "error" in result:
        raise OSError(result["error"])
    return result


def probe():
    """User-requested discovery. No WPD child folders opened and no stream started."""
    if not _operation.acquire(False):
        raise RuntimeError(_busy)
    try:
        try:
            result = _call("probe", 15)
        except OSError as exc:
            result = dict(devices=[], drives=[], warnings=[str(exc)],
                          wpd=dict(status="unavailable", message=str(exc), available=False, devices=[]))
        webcam = _live.probe()
        devices = result["devices"]
        connected = bool(devices or result["wpd"]["devices"])
        text = ("已识别富士 USB 设备。" if devices else
                "发现富士便携设备入口。" if connected else "暂未确认富士相机连接。")
        if webcam["available"]:
            text += " 已列出视频源，尚未打开取景。"
        return dict(result, summary=text, connected=connected, webcam=webcam)
    finally:
        _operation.release()


def list_media():
    """Read only the selected camera class's virtual SLOT/DCIM trees."""
    if not _operation.acquire(False):
        return _listing("busy", _busy)
    try:
        return _call("list", 60)
    except OSError as exc:
        return _listing("unavailable", str(exc), warnings=[str(exc)])
    finally:
        _operation.release()


def _commit(part, destination, row):
    backend = _backend()
    if not backend._file(part) or part.stat().st_size != row["size"]:
        raise OSError("传输长度与选择时不符")
    if part.suffix.lower() in _shell.JPEG:
        with backend._images._image(part) as (im, raw_size):
            if im.format != "JPEG":
                raise ValueError("非 JPEG 内容")
            im.draft("RGB", (1024, 1024))
            im.load()
    target = backend._path(destination/row["name"], output=True)
    if os.name == "nt":
        os.rename(part, target)
    else:
        os.link(part, target)
    return str(target)


def import_selected(rows, destination, *, on_progress=None, stop_event=None):
    """Import only the selected items. No automatic sync, deletion or overwriting."""
    rows = [rows] if isinstance(rows, (str, os.PathLike, dict)) else list(rows)
    if not _operation.acquire(False):
        raise RuntimeError(_busy)
    try:
        folder = _backend()._path(destination, output=True)
        if folder.exists() and not folder.is_dir():
            raise ValueError("导入目标需为本机目录")
        result = dict(copied=[], skipped=[], warnings=[], cancelled=False)

        def finished(src, copy=None, error=None):
            key = "copied" if copy else "skipped"
            result[key].append(copy or str(src))
            if error:
                result["warnings"].append(error if error.startswith("跳过 ") else f"跳过 {Path(src).name}，{error}")
            if on_progress:
                on_progress(dict(done=len(result["copied"])+len(result["skipped"]), total=len(rows),
                                 name=Path(src).name, status=key))

        def stopping():
            return stop_event is not None and stop_event.is_set()

        pending = []
        for r in rows:
            if stopping():
                break
            if isinstance(r, dict) and r.get("source") == "wpd":
                try:
                    row = _row(r["slot"], r)
                    if r["name"] != row["name"] or r["kind"] != row["kind"]:
                        raise ValueError("媒体名称或格式不符")
                    if (folder/row["name"]).exists():
                        raise FileExistsError("已有同名文件")
                    pending.append(row)
                except (KeyError, ValueError, TypeError, OSError) as exc:
                    finished(r.get("path", "?"), error=str(exc))
            else:
                path = r.get("path", "") if isinstance(r, dict) else r
                try:
                    if isinstance(r, dict):
                        if r.get("source") not in (None, "local") or not Path(path).is_absolute():
                            raise ValueError("请选择当前的本机索引或 WPD 媒体")
                        attr = _backend()._path(path).stat()
                        if (r.get("size"), r.get("mtime")) != (attr.st_size, attr.st_mtime):
                            raise ValueError("选择后源媒体有变化，请刷新目录")
                    local = _backend().import_media([path], folder)
                    if local["copied"]:
                        finished(path, local["copied"][0])
                    else:
                        finished(path, error=local["warnings"][0])
                except (OSError, ValueError) as exc:
                    finished(path, error=str(exc))
        for offset in range(0, len(pending), 8):
            if stopping():
                break
            batch = pending[offset:offset+8]
            size = sum(r["size"] for r in batch)
            folder.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(folder).free < size:
                for row in batch:
                    finished(row["path"], error="本机可用空间不足")
                continue
            with tempfile.TemporaryDirectory(dir=folder, prefix=".gfx-wpd-") as tmp:
                try:
                    reply = _call("receive", min(3600, 100*len(batch)+size//1048576),
                                  work=tmp, rows=batch)
                except OSError as exc:
                    for row in pending[offset:]:
                        finished(row["path"], error=str(exc))
                    break
                for i, row in enumerate(batch):
                    if stopping():
                        break
                    try:
                        if reply["received"][i] is not True:
                            raise OSError("媒体已变化、设备断开或传输未完成")
                        part = Path(tmp)/(str(i) + "." + row["kind"].lower())
                        copy = _commit(part, folder, row)
                    except (ValueError, OSError, KeyError, IndexError) as exc:
                        finished(row["path"], error=str(exc))
                    else:
                        finished(row["path"], copy)
        result["remaining"] = len(rows) - len(result["copied"]) - len(result["skipped"])
        result["cancelled"] = stopping() and result["remaining"] > 0
        return result
    finally:
        _operation.release()


class LiveView:
    """Synchronous producer. Call start in a worker, stop from any thread."""
    def __init__(self):
        self._lock = threading.Lock()
        self._stop = None

    @property
    def running(self):
        with self._lock:
            return self._stop is not None

    def stop(self):
        with self._lock:
            if self._stop is not None:
                self._stop.set()

    def start(self, on_frame, on_status, *, timeout=10):
        if not callable(on_frame) or not callable(on_status):
            raise ValueError("需要画面和状态两个回调")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("请指定正数秒的等待时限")
        stop = threading.Event()
        if not _operation.acquire(False):
            raise RuntimeError(_busy)
        with self._lock:
            self._stop = stop
        state = dict(status="", message="", received=0, delivered=0, dropped=0, device=None)

        def send(status, message):
            if state["status"] != status:
                state.update(status=status, message=message)
                on_status(state.copy())

        def notice(info):
            if info["status"] in ("probing", "opening"):
                state["device"] = info.get("device")
                send(info["status"], info["message"])

        try:
            try:
                with closing(_live.frames("usb", timeout=timeout, stop_event=stop, on_status=notice)) as frames:
                    for image in frames:
                        if stop.is_set():
                            break
                        meta = dict(image.info["gfx_live"])
                        state.update(received=state["received"]+1, dropped=meta["dropped"], device=meta["device"])
                        if meta["camera_warning"]:
                            send("camera_warning", "X Webcam 返回相机警告图，尚无可用画面。")
                            continue
                        if meta["standby"]:
                            send("standby", "X Webcam 等待相机，已排除占位画面。")
                            continue
                        if meta["freeze_candidate"]:
                            send("freeze_candidate", "画面持续静止，可能冻结，也可能是静态场景。")
                        else:
                            send("receiving", "已收到非占位视频帧。")
                        if stop.is_set():
                            break
                        meta["usable"] = not meta["freeze_candidate"]
                        on_frame(image, meta)
                        state["delivered"] += 1
            except _live.SourceError as exc:
                if not stop.is_set():
                    send(exc.code, str(exc))
                    return state.copy()
            if stop.is_set():
                send("stopped", "已释放取景。")
            else:
                send("disconnected", "视频源已停止返回画面。")
            return state.copy()
        finally:
            with self._lock:
                self._stop = None
            _operation.release()


if __name__ == "__main__" and sys.argv[1:] == ["--wpd-worker"]:
    try:
        response = _worker(json.load(sys.stdin))
    except ImportError:
        response = {"error": "当前 Python 环境缺少 Windows 便携设备支持。"}
    except (ValueError, OSError) as exc:
        response = {"error": str(exc)}
    except Exception:
        response = {"error": "Windows 便携设备未就绪，或设备连接已变化。"}
    print(json.dumps(response, ensure_ascii=True))
