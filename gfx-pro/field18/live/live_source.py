"""GFX PRO 0.18.00. A read-only DirectShow source and bounded local playback.

No camera opens at import or during enumeration. Use closing(frames(...)) if
the consumer can stop early. Pillow is only needed to decode frames.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import warnings

VERSION = "0.18.00"
_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_IMAGES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
_DEMUX = {".mp4": "mov", ".mov": "mov", ".m4v": "mov", ".avi": "avi",
          ".mkv": "matroska", ".webm": "matroska", ".mpg": "mpeg", ".mpeg": "mpeg"}
_MAX_IMAGES = 10000
_MAX_PIXELS = 120_000_000
_MAX_VIDEO_PIXELS = 36_000_000
_LIVE_QUIT_GRACE = 2.0
# Full friendly names only. In particular, GFX100S II, generic webcams,
# audio-only endpoints, display names with extra tokens and aliases are out.
_FUJI = re.compile(r"(?:FUJIFILM +X +Webcam(?: +2(?:\.0)?)?|(?:FUJIFILM +)?GFX *100S)",
                   re.ASCII | re.IGNORECASE)
_LISTING = re.compile(r'^"([^"\r\n]+)"(?:\s+\((video|audio|none)\))?$', re.I)
_PREFIX = re.compile(r"^\[(?:dshow|in#[0-9]+)\s+@[^\]]+\]\s*", re.I)


class SourceError(RuntimeError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _ffmpeg():
    """Windows app processes may not inherit the user's WinGet PATH."""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    found = shutil.which(name)
    if found:
        return os.path.abspath(found)
    base = os.environ.get("LOCALAPPDATA")
    if base and os.name == "nt":
        path = Path(base)/"Microsoft/WinGet/Links/ffmpeg.exe"
        if path.is_file():
            return str(path)
    return None


def _result(status, message, devices=()):
    ready = status == "ready" and len(devices) == 1
    return dict(version=VERSION, status=status, available=ready, message=message,
                device=devices[0] if ready else None, devices=list(devices),
                backend="dshow", camera_verified=False)


def _parse_listing(output):
    """Parse both current FFmpeg typed rows and the old section-based list."""
    candidates = []
    section = None
    listing = False
    for line in output.splitlines():
        line = _PREFIX.sub("", line.strip())
        lower = line.lower()
        if "unknown input format" in lower and "dshow" in lower:
            return _result("no_dshow", "当前 FFmpeg 缺少 DirectShow 视频输入。")
        if lower.startswith("directshow video devices"):
            section, listing = "video", True
            continue
        if lower.startswith("directshow audio devices"):
            section, listing = "audio", True
            continue
        if "could not enumerate video devices" in lower and "none found" in lower:
            listing = True
            continue
        row = _LISTING.fullmatch(line)
        if not row:
            continue
        kind = (row[2] or section or "").lower()
        if kind in ("video", "audio"):
            listing = True
        if kind == "video" and _FUJI.fullmatch(row[1]):
            candidates.append(row[1])
    if not listing:
        return _result("probe_error", "未识别到 DirectShow 的设备列表，未开启摄像头。")
    if not candidates:
        return _result("no_device", "未发现富士 X Webcam 或一代 GFX100S 视频源。请检查驱动和连接模式。")
    if len(candidates) > 1:
        return _result("ambiguous", "发现多个符合条件的视频源，已停止自动选择。", candidates)
    return _result("ready", "发现唯一富士视频端点。尚未验证相机连接和画面。", candidates)


def _enumerate(binary, timeout):
    if not binary:
        return _result("no_ffmpeg", "未找到 FFmpeg，可改用图片目录回放。")
    cmd = [binary, "-nostdin", "-hide_banner", "-loglevel", "info",
           "-f", "dshow", "-list_devices", "true", "-i", "dummy"]
    try:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, timeout=timeout, creationflags=_HIDDEN)
    except subprocess.TimeoutExpired:
        return _result("timeout", "列举视频源超时，未启动取景。")
    except OSError:
        return _result("probe_error", "无法启动 FFmpeg 进行只读枚举。")
    # Some FFmpeg versions exit with an error after emitting a valid list.
    # Never return the other device names, hardware paths or raw process log.
    return _parse_listing(result.stderr.decode("utf-8", errors="replace"))


def probe() -> dict:
    """Enumerate only. An installed virtual source is not proof of a camera."""
    return _enumerate(_ffmpeg(), 8.0)


def _local(source):
    try:
        raw = os.fspath(source)
        if (not isinstance(raw, str) or not raw or "\0" in raw or raw.startswith(("\\\\", "//"))
                or ":" in os.path.splitdrive(raw)[1]):
            raise ValueError
        path = Path(raw).absolute()
        if os.name == "nt":
            import ctypes
            # Reject removable, remote and unknown locations before touching content.
            if path.drive.startswith("\\") or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3:
                raise ValueError
        if any(p.is_symlink() or p.is_junction() for p in (*reversed(path.parents), path)):
            raise ValueError
        if path.is_dir():
            return "folder", path
        if path.suffix.lower() in _DEMUX and path.is_file():
            return "video", path
    except (TypeError, OSError, ValueError, RuntimeError):
        pass
    raise SourceError("invalid_source", "请指定 usb、本机固定磁盘上的视频文件或图片目录。")


def _capture_command(binary, device):
    if not isinstance(device, str) or not _FUJI.fullmatch(device):
        raise SourceError("no_device", "拒绝开启未获确认的视频源。")
    return [binary, "-stdin", "-hide_banner", "-loglevel", "error", "-f", "dshow",
            "-rtbufsize", "16M", "-i", "video=" + device]


def _play_command(binary, path):
    # Use only local media, with a fixed demuxer, never a playlist or URL.
    return [binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
            "-protocol_whitelist", "file", "-f", _DEMUX[path.suffix.lower()], "-i", str(path)]


def _decode_command(cmd):
    return [*cmd, "-map", "0:v:0", "-an", "-sn", "-dn", "-fps_mode", "passthrough",
            "-c:v", "ppm", "-pix_fmt", "rgb24", "-f", "image2pipe", "pipe:1"]


def is_standby(image) -> bool:
    """Both the waiting logo and the camera warning must stay out of baselines."""
    return _standby_kind(image) is not None


def _standby_kind(image):
    """Recognise the dark X Webcam waiting graphic using regions, not a saved template.

    Fit the active region first so that scaling, black bars and mirroring work.
    A dark room or motionless photo alone is not evidence of the standby graphic.
    """
    from PIL import Image, ImageChops, ImageStat
    if image.width < 96 or image.height < 64:
        return None
    frame = image.resize((192,144),Image.Resampling.BOX).convert("RGB")
    red,green,blue = frame.split()
    color = ImageChops.subtract(ImageChops.lighter(ImageChops.lighter(red,green),blue),
                                ImageChops.darker(ImageChops.darker(red,green),blue))
    if sum(color.histogram()[16:]) > frame.width*frame.height*0.01:
        return None
    luma = frame.convert("L")
    hist = luma.histogram()
    black = max(range(25),key=hist.__getitem__)
    if sum(hist[:black+6]) < frame.width*frame.height*0.35:
        return None
    box = luma.point(lambda v: 255 if v>black+15 else 0).getbbox()
    if not box or box[2]-box[0] < 100 or box[3]-box[1] < 54:
        return None
    shape = luma.crop(box).resize((160,120),Image.Resampling.BILINEAR)
    # The two variants have identical arms, lettering and voids. Only their
    # centres differ: uninterrupted grey, or two small lighter pictograms.
    arms = ((4,4,13,12),(147,4,156,12),(4,108,13,116),(147,108,156,116))
    voids = ((60,5,100,25),(60,96,100,115),(3,40,20,80),(140,40,157,80))
    levels = [ImageStat.Stat(shape.crop(rect)).mean[0] for rect in arms]
    if min(levels)<black+17 or max(levels)>black+76 or max(levels)-min(levels)>12:
        return None
    if any(ImageStat.Stat(shape.crop(rect)).mean[0] > black+7 for rect in voids):
        return None
    def bright(part):
        return sum(part.histogram()[black+106:])

    top = bright(shape.crop((26,22,134,51)))
    bottom = bright(shape.crop((26,69,134,100)))
    if not (160 <= min(top,bottom) <= max(top,bottom) <= 1050
            and min(top,bottom) >= 0.65*max(top,bottom)):
        return None
    outside = bright(shape)-top-bottom
    centre = ImageStat.Stat(shape.crop((76,56,84,64))).mean[0]
    if (outside <= 30 and black+17 <= centre <= black+76
            and max(levels+[centre])-min(levels+[centre]) <= 12):
        return "waiting"

    icons = shape.crop((68,53,92,67))
    if outside-bright(icons)>30:
        return None
    grey = sum(levels)/4
    contrast = shape.getextrema()[1]-grey
    # A dim gap separates the camera and warning triangle. Permit mirroring.
    if ImageStat.Stat(icons.crop((11,2,13,12))).mean[0] > grey+contrast*0.21:
        return None
    threshold = round(grey+contrast*0.36)
    counts = sorted(sum(icons.crop((x,0,x+12,14)).histogram()[threshold:]) for x in (0,12))
    if (25 <= counts[0] <= 60 and 44 <= counts[1] <= 87
            and grey+contrast*0.45 <= icons.getextrema()[1] <= grey+contrast*0.85):
        return "camera_warning"
    return None


def _read_frame(stream):
    """Read a complete, self-sized RGB frame. Never publish a partial pipe read."""
    from PIL import Image
    tag = stream.readline(8)
    if not tag:
        return None
    if tag != b"P6\n":
        raise SourceError("invalid_frame", "视频帧头无效，已停止读取。")
    size = re.fullmatch(rb"([1-9]\d{0,4}) ([1-9]\d{0,4})\n", stream.readline(32))
    if not size or stream.readline(8) != b"255\n":
        raise SourceError("invalid_frame", "视频帧尺寸或位深无效。")
    width, height = int(size[1]), int(size[2])
    if width*height > _MAX_VIDEO_PIXELS:
        raise SourceError("invalid_frame", "视频单帧超出像素上限。")
    count = width*height*3
    data = stream.read(count)
    if len(data) != count:
        raise SourceError("truncated", "取景流中途结束，已丢弃不完整的帧。")
    return Image.frombytes("RGB", (width,height), data)


class _Still:
    """Near-static pixels are a hint, never a device/disconnection verdict."""
    def __init__(self):
        self.anchor = None
        self.size = None

    def observe(self, image, now, live):
        from PIL import Image, ImageChops, ImageStat
        standby = _standby_kind(image)
        if standby is not None:
            self.anchor = self.size = None
            return dict(standby=True,camera_warning=standby=="camera_warning",
                        freeze_candidate=False,still_frames=0,still_s=None)
        small = image.resize((64, 36), Image.Resampling.BOX)
        same = False
        if self.anchor is not None and image.size == self.size:
            delta = ImageChops.difference(small, self.anchor)
            same = max(ImageStat.Stat(delta).mean) <= 0.5 and max(m for _,m in delta.getextrema()) <= 5
        if not same:
            self.anchor, self.size = small, image.size
            self.count, self.start = 1, now
        else:
            self.count += 1
        elapsed = max(0.0, now-self.start)
        frozen = self.count >= 8 and (not live or elapsed >= 2.0)
        return dict(standby=False,camera_warning=False,freeze_candidate=frozen, still_frames=self.count,
                    still_s=round(elapsed,3) if live else None)


def _pictures(path, stop_event):
    from PIL import Image
    try:
        files = []
        for candidate in path.iterdir():
            if stop_event is not None and stop_event.is_set():
                return
            if (candidate.suffix.lower() in _IMAGES and not candidate.is_symlink()
                    and not candidate.is_junction() and candidate.is_file()):
                files.append(candidate)
                if len(files) > _MAX_IMAGES:
                    raise SourceError("too_many_files", "图片过多，请按批次拆分目录。")
    except OSError as exc:
        raise SourceError("read_error", "无法读取回放目录。") from exc
    if not files:
        raise SourceError("empty", "本机目录中没有可回放的图片。")

    def natural(p):
        return tuple(int(s) if s.isdecimal() else s.casefold() for s in re.split(r"(\d+)",p.name)),p.name

    for file in sorted(files,key=natural):
        if stop_event is not None and stop_event.is_set():
            return
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore",Image.DecompressionBombWarning)
                with Image.open(file,formats=("JPEG","PNG","BMP","TIFF","WEBP")) as original:
                    if original.width*original.height > _MAX_PIXELS:
                        raise SourceError("invalid_frame", "图片超过 1.2 亿像素上限。")
                    image=original.convert("RGB")
                    image.info.clear()
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise SourceError("decode_error", "图片解码失败，请检查回放文件 " + file.name) from exc
        yield image,file.name


def _stop_process(proc, live):
    """Let FFmpeg close DirectShow before resorting to process termination."""
    if live and proc.poll() is None:
        try:
            # Private CLI pipe, never the parent console or the camera.
            proc.stdin.write(b"q\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            # The other end can close between poll() and write().
            pass
        try:
            proc.wait(timeout=_LIVE_QUIT_GRACE)
            return
        except subprocess.TimeoutExpired:
            pass
    if proc.poll() is None:
        proc.terminate()
    try:
        proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


def _pipe(cmd, live, timeout, stop_event, first_deadline):
    """Keep the most recent live image, but apply backpressure during replay."""
    try:
        proc=subprocess.Popen(_decode_command(cmd),stdin=subprocess.PIPE if live else subprocess.DEVNULL,
                              stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,creationflags=_HIDDEN,bufsize=64*1024)
    except OSError as exc:
        raise SourceError("open_error", "无法启动本机视频读取进程。") from exc
    packets=queue.Queue(maxsize=1)
    stopping=threading.Event()
    finished=threading.Event()
    errors=[]

    def read():
        detector=_Still()
        seq=0
        try:
            while not stopping.is_set():
                image=_read_frame(proc.stdout)
                if image is None or stopping.is_set():
                    break
                seq+=1
                now=time.monotonic()
                packet=(seq,image,now,detector.observe(image,now,live))
                while not stopping.is_set():
                    try:
                        packets.put(packet,timeout=0 if live else 0.05)
                        break
                    except queue.Full:
                        if live:
                            try:
                                packets.get_nowait()
                            except queue.Empty:
                                pass
        except SourceError as exc:
            errors.append(exc)
        except Exception:
            errors.append(SourceError("decode_error","读取视频帧失败。"))
        finally:
            finished.set()
            # This thread remains the only stdout reader. FFmpeg can still
            # flush several frames after q, including after a parser error.
            if live:
                try:
                    while proc.stdout.read1(64*1024):
                        pass
                except (OSError, ValueError):
                    pass

    worker=threading.Thread(target=read,name="gfx-live-rgb",daemon=True)
    deadline=first_deadline
    seq=0
    try:
        worker.start()
        while stop_event is None or not stop_event.is_set():
            remaining=deadline-time.monotonic()
            if remaining <= 0:
                raise SourceError("timeout", "等待下一帧超时。" if seq else "等待第一帧超时。")
            try:
                packet=packets.get(timeout=min(0.05,remaining))
            except queue.Empty:
                if not finished.is_set() or not packets.empty():
                    continue
                if errors:
                    raise errors[0]
                if live:
                    raise SourceError("disconnected" if seq else "open_error",
                                      "取景流已断开。" if seq else "视频端点未返回画面，请检查相机连接或占用。")
                status=proc.poll()
                if status is None:
                    continue
                if status or not seq:
                    raise SourceError("decode_error", "本机视频解码失败或没有可播放的画面。")
                return
            if stop_event is not None and stop_event.is_set():
                return
            seq=packet[0]
            yield packet
            deadline=time.monotonic()+timeout
    finally:
        stopping.set()
        try:
            _stop_process(proc,live)
        finally:
            if proc.stdin is not None:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            if worker.ident is not None:
                worker.join(timeout=2)
            proc.stdout.close()


def frames(source, timeout=10, *, stop_event=None, on_status=None, fixture=False):
    """Yield independent PIL RGB images; image.info['gfx_live'] contains telemetry."""
    if isinstance(timeout,bool) or not isinstance(timeout,(int,float)) or not math.isfinite(timeout) or timeout<=0:
        raise ValueError("timeout 必须是正数秒。")
    live=source=="usb"
    if live and fixture:
        raise SourceError("invalid_source","夹具只能使用本地回放。")
    kind="usb" if live else "replay"
    origin="USB" if live else "SIM" if fixture else "REPLAY"
    device=None
    delivered=last=0
    initial=time.monotonic()
    state="closed"
    prior=None

    def send(status, message):
        if on_status:
            on_status(dict(status=status,message=message,source_kind=kind,origin=origin,
                           device=device,received=delivered,dropped=last-delivered))

    def annotate(image,seq,now,metrics,filename=None):
        nonlocal delivered,last,prior
        delivered+=1
        gap=seq-last-1
        last=seq
        meta=dict(origin=origin,source_kind=kind,device=device,seq=seq,
                  elapsed_s=round(max(0,now-initial),3),dropped=seq-delivered,skipped=gap,
                  filename=filename,**metrics)
        image.info["gfx_live"]=meta
        current = ("standby" if meta["standby"] else
                   "freeze_candidate" if meta["freeze_candidate"] else "receiving")
        if current != prior:
            prior = current
            send(current,{"standby":"X Webcam 等待画面，请排除此帧。",
                          "freeze_candidate":"画面持续静止，可能冻结，也可能是静态场景。",
                          "receiving":"已收到视频帧。" if live else "正在回放本机资料。"}[current])
        return image

    try:
        if stop_event is not None and stop_event.is_set():
            state="stopped"
            return
        if live:
            send("probing","正在只读列举富士视频源。")
            if stop_event is not None and stop_event.is_set():
                state="stopped"
                return
            binary=_ffmpeg()
            info=_enumerate(binary,min(timeout,8.0))
            if not info["available"]:
                raise SourceError(info["status"],info["message"])
            device=info["device"]
            cmd=_capture_command(binary,device)
        else:
            kind,path=_local(source)
            if kind=="video":
                binary=_ffmpeg()
                if not binary:
                    raise SourceError("no_ffmpeg","视频回放需要 FFmpeg。")
                cmd=_play_command(binary,path)
        if stop_event is not None and stop_event.is_set():
            state="stopped"
            return
        if kind=="folder":
            detector=_Still()
            previous=time.monotonic()
            for seq,(image,name) in enumerate(_pictures(path,stop_event),1):
                now=time.monotonic()
                if now-previous > timeout:
                    raise SourceError("timeout","读取图片超时。")
                yield annotate(image,seq,now,detector.observe(image,now,False),name)
                previous=time.monotonic()
        else:
            send("opening","正在等待富士视频画面。" if live else "正在打开本机视频。")
            if stop_event is not None and stop_event.is_set():
                state="stopped"
                return
            with closing(_pipe(cmd,live,timeout,stop_event,initial+timeout)) as stream:
                for seq,image,now,metrics in stream:
                    yield annotate(image,seq,now,metrics)
        state="stopped" if stop_event is not None and stop_event.is_set() else "eof"
    except SourceError as exc:
        state="error"
        send(exc.code,str(exc))
        raise
    finally:
        if state!="error":
            send(state,"回放结束。" if state=="eof" else "已停止读取。")


def main(argv=None):
    parser=argparse.ArgumentParser(description="GFX PRO · USB-C 视频源与离线回放，仅输出状态。")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--probe",action="store_true",help="仅列举，不打开摄像头（默认）")
    group.add_argument("--source",help="usb 或本机图片目录、视频文件")
    parser.add_argument("--fixture",action="store_true",help="将回放标为模拟数据")
    parser.add_argument("--count",type=int,default=1,help="最多读取帧数，默认 1")
    parser.add_argument("--timeout",type=float,default=10)
    args=parser.parse_args(argv)
    if args.source is None:
        print(json.dumps(probe(),ensure_ascii=False))
        return 0
    if args.count<1 or not math.isfinite(args.timeout) or args.timeout<=0:
        parser.error("帧数和超时必须大于零。")
    try:
        with closing(frames(args.source,args.timeout,fixture=args.fixture)) as stream:
            for i,image in enumerate(stream,1):
                print(json.dumps(dict(size=image.size,**image.info["gfx_live"]),ensure_ascii=False),flush=True)
                if i>=args.count:
                    break
        return 0
    except SourceError as exc:
        print(json.dumps(dict(status=exc.code,message=str(exc)),ensure_ascii=False),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
