"""GFX PRO 0.25.00 · read one local BB/GP archive and decode local MOV copies."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from itertools import combinations
from fractions import Fraction
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.25.00"


def _reader():
    spec = spec_from_file_location("_field25_gp", ROOT / "field19/logs_reader.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gp = _reader()
bb = gp._bb  # Same field17 page parser and VIDEO grammar as the project reader.
RATES = {"23.98": Fraction(24000, 1001), "24": Fraction(24), "25": Fraction(25),
         "29.97": Fraction(30000, 1001), "50": Fraction(50),
         "59.94": Fraction(60000, 1001), "60": Fraction(60)}
SIZES = {"fhd": (1920, 1080), "uhd": (3840, 2160), "dci": (4096, 2160),
         "og2880": (2880, 2160), "og3200": (3200, 2400), "og3840": (3840, 2880)}
TARGETS = ("auto", "4:3", "4k60", *SIZES)


def local(path):
    p = Path(path)
    if os.name == "nt" and (p.drive.startswith("\\") or
                           (p.drive and p.drive.lower() != ROOT.drive.lower())):
        raise ValueError("只读本机项目同盘的归档副本")
    p = p.absolute()
    if os.name == "nt" and p.drive.lower() != ROOT.drive.lower():
        raise ValueError("请使用本机项目所在盘")
    if any(x.is_symlink() or x.is_junction() for x in (*reversed(p.parents), p)):
        raise ValueError("归档路径不可经链接或目录联接")
    return p


def _pages(directory):
    root = local(directory)
    if not root.is_dir():
        raise ValueError("日志副本目录不存在")
    pages = {}
    for file in root.iterdir():
        if not (bb.FILENAME.fullmatch(file.name) or gp._GP.fullmatch(file.name)):
            continue
        if len(pages) >= bb.MAX_BLOCK + 8192:
            raise ValueError("日志数量超限")
        pages[file.name] = b""
        try:
            if not file.is_symlink() and not file.is_junction() and file.is_file():
                with file.open("rb") as stream:
                    pages[file.name] = stream.read(bb.MAX_PAGE + 1)
        except OSError:
            pass  # Let the page reader report unreadable pages.
    return pages


def _captures(pages, origin, warnings):
    bank, entries = gp.catalog(), {}
    for name, data in pages.items():
        match = gp._GP.fullmatch(name)
        if not match:
            continue
        number = int(match[1])
        if not 1 <= number <= 8192 or number in entries:
            warnings.append(f"{name} 页码冲突或越界")
            entries[number] = []
            continue
        entries[number] = []
        try:
            entries[number] = [dict(r, page=name) for r in gp.gp_rows(data, bank)
                               if r["origin"] == origin]
        except ValueError:
            warnings.append(f"{name} GP 页无效")
    photos = [r for n in sorted(entries) for r in entries[n]]
    if any(p["write_lost"] or p["dropped"] for p in photos):
        warnings.append("GP 有丢失或写入未确认")
    return photos


def _intervals(events):
    # A return contains no frame size. Pair only adjacent matching calls, even
    # with other valid movie events, and never bridge a gap in the BB sequence.
    intervals = []
    for x, y in zip(events, events[1:]):
        if (x["origin"] != y["origin"] or x["session"] != y["session"] or
                x["action"] != "forward" or y["action"] != "return" or
                (x["a"], y["a"]) not in ((2, 10), (4, 11), (8, 10), (9, 11)) or
                y["seq"] != x["seq"] + 1 or y["lost"] != x["lost"] or
                y["block"] - x["block"] not in (0, 1)):
            continue
        ticks = (y["tick10"] - x["tick10"]) & 0xffffffff
        if ticks < 0x80000000:
            intervals.append(dict(side="UI" if y["a"] == 10 else "service",
                                  lane=x["lane"], seq=x["seq"], return_seq=y["seq"],
                                  return_nonzero=bool(y["b"]), elapsed_ms=ticks * 10))
    return intervals


def _timings(intervals):
    durations = defaultdict(list)
    for r in intervals:
        durations[r["lane"], r["side"]].append(r["elapsed_ms"])
    return [dict(lane=lane, side=side, n=len(values), median_ms=statistics.median(values),
                 max_ms=max(values)) for (lane, side), values in sorted(durations.items())]


def analyze_pages(pages, session=None, origin="CAMERA"):
    """Default to the latest session of the requested origin, never the last VIDEO."""
    if origin not in bb.ORIGINS:
        raise ValueError("来源必须是 CAMERA 或 SIM")
    if session is not None and (type(session) is not int or not 1 <= session <= bb.MAX_BLOCK):
        raise ValueError("会话号超出日志范围")
    video = bb.analyze_pages(pages)
    warnings = list(video["warnings"])
    groups = [s for s in video["sessions"] if s["origin"] == origin]
    if session is None and groups:
        session = groups[-1]["session"]
    selected = next((s for s in groups if s["session"] == session), None)
    if not selected:
        warnings.append("无指定来源的有效会话，录像阶段未知")
    events = [r for r in video["events"] if (r["origin"], r["session"]) == (origin, session)]
    rows = []
    bad = set(video["bad_blocks"])
    for name, data in pages.items():
        match = bb.FILENAME.fullmatch(name)
        if match and int(match[1]) not in bad and groups:
            rows.extend(r for r in bb._page(int(match[1]), data) if r["origin"] == origin)
    multiplicity = Counter((r["session"], r["seq"]) for r in rows)
    refs = defaultdict(list)
    samples = []
    for r in rows:
        if r["kind"] == 15 and r["a"] > 0 and r["b"] == 0:
            refs[r["a"], r["tick10"]].append(r)
        if (r["session"] == session and multiplicity[session, r["seq"]] == 1
                and r["kind"] == 8 and ((r["a"] == 1 and r["b"] <= 2)
                or (r["a"] == 2 and 1 <= r["b"] <= 11)
                or (r["a"] == 3 and 12 <= r["b"] <= 23))):
            samples.append(r)
    photos = _captures(pages, origin, warnings)
    counts = Counter((p["sequence"], p["tick10"]) for p in photos)
    if any(n > 1 or len(refs[key]) > 1 for key, n in counts.items()):
        warnings.append("GP 序号和计时对应多个候选，已排除歧义关联")
    linked = []
    for photo in photos:
        key = photo["sequence"], photo["tick10"]
        links = refs[key]
        if (len(links) == counts[key] == 1 and links[0]["session"] == session
                and multiplicity[session, links[0]["seq"]] == 1):
            linked.append(dict(photo, bb_seq=links[0]["seq"]))
    intervals = _intervals(events)
    return dict(origin=origin, session=session, selected=selected,
                available=[s["session"] for s in groups], bad_blocks=video["bad_blocks"],
                valid_pages=video["valid_pages"], partial=bool(warnings), warnings=warnings,
                actions=dict(Counter(e["action"] for e in events)), events=events,
                intervals=intervals, timing=_timings(intervals),
                focus_samples=sorted(samples, key=lambda r:r["seq"]),
                gp_rows_in_archive=len(photos), gp_candidates=linked,
                video_stage="events" if events else "unknown", recording="unknown",
                lens_hit="unknown")


def analyze_logs(directory, session=None, origin="CAMERA"):
    return analyze_pages(_pages(directory), session, origin)


def _tool(name, args, timeout):
    exe = shutil.which(name)
    if not exe:
        raise RuntimeError(f"本机缺少 {name}")
    p = subprocess.run([exe, "-v", "error", *args], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=timeout)
    if p.returncode or p.stderr.strip():
        raise ValueError(f"{name} 读取或解码失败，退出码 {p.returncode}")
    return p.stdout


def _rate(value):
    return next((name for name, f in RATES.items() if abs(f-value) <= Fraction(1, 200)), None)


def _metadata(info):
    video = [s for s in info["streams"] if s["codec_type"] == "video"]
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if len(video) != 1 or not audio:
        raise ValueError("需要一条视频流及配套音频")
    v, a = video[0], audio[0]
    size = (v["width"], v["height"])
    mode = next((k for k, pair in SIZES.items() if pair == size), None)
    if not mode or v["codec_name"] not in ("h264", "hevc"):
        raise ValueError("画幅或编码超出本轮验收范围")
    if v.get("sample_aspect_ratio", "1:1") not in ("1:1", "N/A"):
        raise ValueError("非方形像素")
    rate, nominal = Fraction(v["avg_frame_rate"]), Fraction(v["r_frame_rate"])
    label = _rate(rate)
    if not label or _rate(nominal) != label:
        raise ValueError("平均帧率与标称帧率不一致或非支持档")
    seconds, frames = Fraction(v["duration"]), int(v["nb_frames"])
    if frames < 2 or seconds <= 0 or abs(seconds * rate - frames) > 1:
        raise ValueError("视频时长与帧数不一致")
    duration = Fraction(a["duration"])
    if min(duration, int(a["sample_rate"]), int(a["channels"])) <= 0:
        raise ValueError("音轨为空")
    start = Fraction(a.get("start_time", "0")) - Fraction(v.get("start_time", "0"))
    if max(abs(start), abs(start + duration - seconds)) > Fraction(1, 5):
        raise ValueError("音视频首尾偏差超过 200 ms")
    return dict(mode=mode, width=size[0], height=size[1], fps=label, rate=str(rate),
                seconds=float(seconds), frames=frames, codec=v["codec_name"],
                pixel_format=v.get("pix_fmt"), audio=a["codec_name"], audio_seconds=float(duration),
                bitrate=int(v["bit_rate"]) if str(v.get("bit_rate")).isdigit() else None)


def _cadence(raw, info):
    """Input timestamps for frames which actually reached FFmpeg's output."""
    pts = []
    step = 1 / RATES[info["fps"]]
    for row in raw.decode("ascii").splitlines():
        stamp, base = row.split()
        unit = Fraction(base)
        if not 0 < unit <= step:
            raise ValueError("无有效帧时基")
        t = int(stamp) * unit
        if pts and (t <= pts[-1] or abs(t - pts[0] - len(pts)*step) > min(unit, step/2)):
            raise ValueError(f"第 {len(pts)+1} 帧时间戳跳变或不连续")
        pts.append(t)
    if len(pts) != info["frames"]:
        raise ValueError("解码帧数与声明帧数不符")
    duration = pts[-1] - pts[0] + step
    if abs(float(duration) - info["seconds"]) > float(step):
        raise ValueError("解码时间跨度与视频时长不符")
    return dict(decoded_frames=len(pts), decoded_seconds=float(duration),
                measured_fps=float((len(pts) - 1)/(pts[-1] - pts[0])),
                max_frame_gap_ms=float(max(y-x for x, y in zip(pts, pts[1:])) * 1000))


def decode_clip(path, target="auto", fps=None, timeout=300):
    file = local(path)
    if file.suffix.lower() not in (".mov", ".mp4") or not file.is_file():
        raise ValueError("需要本机 MOV 或 MP4 原片副本")
    if target not in TARGETS or fps is not None and fps not in RATES:
        raise ValueError("目标画幅或帧率无效")
    inp = ["-protocol_whitelist", "file", "-f", "mov", "-i", str(file)]
    raw = _tool("ffprobe", ["-show_entries",
                "stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,nb_frames,"
                "duration,start_time,sample_aspect_ratio,sample_rate,channels,pix_fmt,bit_rate",
                "-of", "json", *inp], min(timeout, 30))
    info = _metadata(json.loads(raw))
    stats = _tool("ffmpeg", ["-nostdin", "-xerror", "-abort_on", "empty_output_stream",
                  "-threads", "4", *inp, "-map", "0:v:0", "-map", "0:a:0",
                  "-fps_mode:v", "passthrough", "-stats_enc_pre:v", "pipe:1",
                  "-stats_enc_pre_fmt:v", "{ptsi} {tbi}", "-f", "null", "-"], timeout)
    info.update(_cadence(stats, info))
    ok = (target in ("auto", info["mode"]) or (target == "4:3" and info["mode"].startswith("og"))
          or (target == "4k60" and info["mode"] == "uhd" and info["fps"] in ("59.94", "60")))
    ok &= fps is None or info["fps"] == fps
    return dict(info, file=file.name, target=target, target_fps=fps,
                accepted=ok, lens_hit="unknown")


def score_focus(path, clips):
    """Independently reviewed 1-based frame numbers. Skip unresolved judgements."""
    samples = defaultdict(list)
    seen = set()
    with local(path).open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != "role,file,lens,af,target,start,end,sharp".split(","):
            raise ValueError("对焦表表头不符")
        for r in reader:
            role = r["role"]
            if None in r or not all(x and x.strip() for x in r.values()):
                raise ValueError("对焦表有多余列或空字段")
            if role not in clips or clips[role]["file"] != r["file"] or r["af"] not in ("AF-S", "AF-C"):
                raise ValueError("对焦表缺对应原片或对焦模式未知")
            clip = clips[role]
            start, end = int(r["start"]), int(r["end"])
            key = (role, start)
            if key in seen or not 1 <= start <= end <= clip["decoded_frames"]:
                raise ValueError("对焦目标切换帧重号或超出原片")
            seen.add(key)
            result = r["sharp"]
            delay = None
            if result not in ("miss", "?"):
                sharp = int(result)
                if not start <= sharp <= end:
                    raise ValueError("合焦帧不在目标观察区间")
                delay = round(float(1000 * (sharp - start) / RATES[clip["fps"]]), 2)
                result = "hit"
            samples[role, r["lens"], r["af"]].append(
                dict(target=r["target"], start=start, end=end, sharp=r["sharp"],
                     result=result, delay_ms=delay))
    out = []
    for (role, lens, af), trials in samples.items():
        times = [t["delay_ms"] for t in trials if t["result"] == "hit"]
        missed = sum(t["result"] == "miss" for t in trials)
        n = len(times) + missed
        out.append(dict(role=role, lens=lens, af=af, trials=trials, hits=len(times),
                        misses=missed, unknown=len(trials)-n, hit_ratio=len(times)/n if n else None,
                        median_hit_ms=statistics.median(times) if times else None))
    return out


def report(*, logs=None, session=None, origin="CAMERA", r34=None, gfx=None, cinema=None,
           target="auto", fps=None, focus=None):
    sources = {k:v for k,v in (("R34",r34),("GFX",gfx),("Cinema",cinema)) if v}
    if not (logs or sources) or session is not None and logs is None:
        raise ValueError("请指定日志副本或本机视频，指定会话时请同时提供日志")
    if not sources and (target != "auto" or fps or focus):
        raise ValueError("指定验片条件时需要原片")
    for a,b in combinations(sources.values(),2):
        if local(a).is_file() and local(b).is_file() and local(a).samefile(local(b)):
            raise ValueError("两个对照项指向同一文件")
    result = dict(version=VERSION, clips={}, errors={}, focus=[], comparison=None, comparisons=[], logs=None)
    if logs:
        try:
            result["logs"] = analyze_logs(logs, session, origin)
        except (ValueError, OSError) as exc:
            result["errors"]["logs"] = str(exc)
    clips = result["clips"]
    for role, file in sources.items():
        try:
            clips[role] = decode_clip(file, target, fps)
        except (ValueError, OSError, RuntimeError, KeyError, TypeError,
                ZeroDivisionError, subprocess.TimeoutExpired) as exc:
            result["errors"][role] = str(exc)
    for a,b in combinations(clips,2):
        left, right = clips[a], clips[b]
        same = all(left[k] == right[k] for k in ("mode", "fps"))
        comparison = dict(same_size_rate=same, same_codec=left["codec"] == right["codec"],
            bitrate_delta_bps=(right["bitrate"] - left["bitrate"]
                               if same and left["bitrate"] and right["bitrate"] else None))
        if (a,b) == ("R34","GFX"):
            result["comparison"] = comparison
        result["comparisons"].append(dict(left=a, right=b, **comparison))
    if focus:
        try:
            result["focus"] = score_focus(focus, clips)
        except (ValueError, OSError, csv.Error) as exc:
            result["errors"]["focus"] = str(exc)
    return result


def _print_report(data):
    if d := data["logs"]:
        s = d["selected"]
        print(d["origin"], f"S{d['session']}" if s else "无匹配会话",
              s["summary"] if s else "录像阶段未知")
        if s:
            print(f"本组丢弃 {s['lost']}，半按屏 {s['half_screens']}，回取景 {s['view_returns']}"
                  f"，AF/触摸采样 {len(d['focus_samples'])}，GP 候选关联 {len(d['gp_candidates'])}"
                  f"（归档共 {d['gp_rows_in_archive']} 条 GP）")
        for event in d["events"]:
            print(f"  #{event['seq']} {event['tick10']*10}ms {event['label']} · {event['detail']}")
        for i in d["timing"]:
            print(f"  {i['lane']} {i['side']} 调用 {i['n']} 组，间隔中位 {i['median_ms']} ms，最长 {i['max_ms']} ms")
        for p in d["gp_candidates"]:
            print(f"  BB #{p['bb_seq']} → {p['page']} {p['filename'] or p['kind']} · {p['route'] or '路由未知'}")
        if d["partial"]:
            print("归档提示", "，".join(d["warnings"][:3]), f"（共 {len(d['warnings'])} 项）")
        print("日志不判定实际起录、成片归属或镜头合焦。")
    for role, c in data["clips"].items():
        label = "已验片" if c["target"] == "auto" and not c["target_fps"] else "符合目标"
        print(role, c["file"], label if c["accepted"] else "不符合目标",
              f"{c['width']}×{c['height']} {c['fps']}p {c['codec']} {c['pixel_format']}",
              f"完整解码 {c['decoded_frames']} 帧 {c['decoded_seconds']:.3f}s",
              f"时间戳 {c['measured_fps']:.3f}p 最大间隔 {c['max_frame_gap_ms']:.3f}ms",
              f"音频 {c['audio_seconds']:.3f}s",
              f"视频 {c['bitrate']/1e6:.3f} Mbps" if c["bitrate"] else "")
    for role, why in data["errors"].items():
        print(role, "读取或验收失败", why)
    for c in data["comparisons"]:
        print(c["left"], c["right"], "尺寸和帧率相同" if c["same_size_rate"] else "两段尺寸或帧率不同，请分档判断")
        if c["bitrate_delta_bps"] is not None:
            print(f"{c['right']} 减 {c['left']} 视频流码率 {c['bitrate_delta_bps']/1e6:+.3f} Mbps")
    for row in data["focus"]:
        print(row["role"], row["lens"], row["af"], "人工复看",
              f"命中 {row['hits']} 失焦 {row['misses']} 未定 {row['unknown']}",
              f"合焦中位 {row['median_hit_ms']} ms" if row["hits"] else "")
    if not data["focus"]:
        print("镜头命中未知，未提供逐目标复看结果。")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--logs", type=Path, help="本机归档 GFXLOG")
    parser.add_argument("--session", type=int)
    parser.add_argument("--origin", choices=["CAMERA", "SIM"], default="CAMERA")
    parser.add_argument("--r34", type=Path)
    parser.add_argument("--gfx", type=Path)
    parser.add_argument("--cinema", type=Path, help="Cinema 电影版原片副本")
    parser.add_argument("--target", choices=TARGETS, default="auto")
    parser.add_argument("--fps", choices=RATES)
    parser.add_argument("--focus", type=Path)
    parser.add_argument("--json", action="store_true")
    args = vars(parser.parse_args())
    machine = args.pop("json")
    try:
        data = report(**args)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    if machine:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _print_report(data)
    if data["errors"] or any(not c["accepted"] for c in data["clips"].values()):
        return 1
    if data["logs"] and not data["logs"]["events"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
