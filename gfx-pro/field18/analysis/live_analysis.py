"""GFX PRO 0.18.00 · relative RGB preview comparisons, entirely in memory.

Inputs are independent Pillow RGB frames from the same fixed view.  No device
access, GUI, image writes, EXIF, reference LUTs or implicit capture.  An image
match describes appearance only.  It cannot certify a camera setting or file.
SPDX-License-Identifier: GPL-2.0-only
"""
from __future__ import annotations

import numpy as np
from PIL import Image

VERSION = "0.18.00"
VERDICTS = ("black", "incomparable", "near_reference", "color_changed",
            "matches_previous", "matches_confirmed", "inconclusive")
_W, _H = 192, 144
_Y = np.array([0.299, 0.587, 0.114], dtype=np.float32)
_WINDOW = np.outer(np.hanning(108), np.hanning(144)).astype(np.float32)
_ROLES = {"reference": "基准", "candidate": "候选", "previous": "前一高亮", "confirmed": "确认目标"}


def _check(frames):
    size = None
    for name, im in frames.items():
        if not isinstance(im, Image.Image):
            raise TypeError(_ROLES[name] + "必须是 Pillow 图像")
        if im.mode != "RGB":
            raise ValueError(_ROLES[name] + "必须为 8 位 RGB")
        if size is None:
            size = im.size
        if im.size != size or min(im.size) < 1:
            raise ValueError("所有帧必须同尺寸且宽高均为正数")


def _small(im):
    method = Image.Resampling.BOX if im.width >= _W and im.height >= _H else Image.Resampling.BILINEAR
    return np.asarray(im.resize((_W, _H), method), dtype=np.float32)


def _center(a, dy=0, dx=0):
    return a[18+dy:126+dy, 24+dx:168+dx]


def _rounded(v):
    return round(float(v), 4)


def _quality(a):
    y = _center(a) @ _Y
    # Video black can be 16. A wide menu may remain bright when only
    # the preview fails. Compare each region with the same part of STD.
    peak = a.max(axis=2)
    zones = {"center": peak[36:108, 48:144], "left": peak[18:126, 10:106],
             "right": peak[18:126, 86:182]}
    dark = {k: _rounded((v <= 20).mean()) for k, v in zones.items()}
    lit = {k: _rounded((v >= 36).mean()) for k, v in zones.items()}
    return {"dark_fraction": dark["center"], "dark": dark, "lit": lit,
            "median_y": _rounded(np.median(y)),
            "contrast": _rounded(y.std()), "clipped": _rounded(((y <= 8) | (y >= 247)).mean())}


def _corr(x, y):
    a, b = x - x.mean(), y - y.mean()
    denom = np.sqrt((a*a).sum() * (b*b).sum())
    return float((a*b).sum() / denom) if denom > 0.01 else 0.0


def _edges(y):
    # A wider difference is less sensitive to compression and subpixel drift.
    return np.stack([y[4:, :-4]-y[:-4, :-4], y[:-4, 4:]-y[:-4, :-4]])


def _align(ref_y, frame):
    """Estimate translation only. Large displacements are rejected, never warped."""
    full_y = frame @ _Y
    view = _center(full_y)
    best = (_corr(ref_y, view), 0, 0)
    if best[0] < .998:
        left = np.fft.rfft2((ref_y-ref_y.mean()) * _WINDOW)
        right = np.fft.rfft2((view-view.mean()) * _WINDOW)
        cross = np.conj(left) * right
        phase = np.fft.irfft2(cross / np.maximum(abs(cross), 1.e-6))
        y, x = np.unravel_index(phase.argmax(), phase.shape)
        dy = int(y) if y <= 54 else int(y)-108
        dx = int(x) if x <= 72 else int(x)-144
        if float(phase.max()) > .04:
            if abs(dy) > 5 or abs(dx) > 6:
                return None, {"dx": dx, "dy": dy, "issue": "shift"}
            for i in range(dy-1, dy+2):
                for j in range(dx-1, dx+2):
                    sim = _corr(ref_y, _center(full_y, i, j))
                    if sim > best[0]+.0001:
                        best = (sim, i, j)
    similarity, dy, dx = best
    view = _center(full_y, dy, dx)
    edge = _corr(_edges(ref_y), _edges(view))
    # A moving foreground can coexist with a highly correlated background.
    fitted = (ref_y-ref_y.mean()) * (view.std()/max(float(ref_y.std()), .1)) + view.mean()
    moved = (abs(view-fitted) > 32).mean()
    issue = ""
    if abs(dy) > 4 or abs(dx) > 5:
        issue = "shift"
    elif similarity < .88 or edge < .65 or moved > .075:
        issue = "scene"
    return _center(frame, dy, dx), {
        "dx": dx, "dy": dy, "scene_corr": _rounded(similarity), "edge_corr": _rounded(edge),
        "unstable_fraction": _rounded(moved), "issue": issue,
    }


def _tiles(frame):
    # 192 equal-area observations, not an average of the whole image.
    return frame.reshape(12, 9, 16, 9, 3).mean((1, 3)).reshape(-1, 3)


def _chroma(rgb):
    return np.hypot(rgb[:, 0]-rgb[:, 1], rgb[:, 2]-rgb[:, 1]) * .70710678


def _diff(a, b):
    delta = b-a
    y, dy = a @ _Y, delta @ _Y
    middle = (y >= 24) & (y <= 226)
    ratio = 1.0 + (float(np.median(dy[middle]/y[middle])) if middle.any() else 0.)
    color = _chroma(delta)
    rgb = abs(delta).mean(axis=1)
    # A gain alone also changes raw R-G/B-G. Allow no attribution to a LUT
    # unless a substantial chromatic difference survives that explanation.
    scaled = _chroma(b-a*ratio)
    values = np.stack((rgb, abs(dy), color, scaled))
    top = np.percentile(values, 90, axis=1)
    mean = np.minimum(values, top[:, None]).mean(axis=1)
    return {
        "rgb_mae": _rounded(mean[0]), "rgb_p90": _rounded(top[0]),
        "luma_delta": _rounded(np.median(dy)), "luma_mae": _rounded(mean[1]),
        "luma_ratio": _rounded(ratio), "chroma": _rounded(mean[2]),
        "chroma_p90": _rounded(top[2]),
        "chroma_after_gain": _rounded(mean[3]), "color_fraction": _rounded((color >= 5).mean()),
    }


def _exposure(d, a, b):
    bias = abs(d["luma_delta"])
    return (bias > 22 or (bias > 8 and not .76 <= d["luma_ratio"] <= 1.28)
            or abs(a["clipped"]-b["clipped"]) > .18
            or (d["luma_mae"] > 5 and min(d["chroma"], d["chroma_after_gain"]) < 2.8))


def _near(d):
    return (d["rgb_mae"] <= 3.5 and d["rgb_p90"] <= 6 and d["luma_mae"] <= 3.5
            and d["chroma"] <= 2.8 and d["chroma_p90"] <= 5.2)


def _distinct(d):
    return (d["chroma"] >= 4.5 and d["chroma_after_gain"] >= 3.5
            and d["color_fraction"] >= .33 and d["chroma_p90"] >= 6)


def _result(code, reason, metrics):
    return {"verdict": code, "reason": reason, "metrics": metrics}


class _Window:
    """Only one call owns this cache. Never reuse old camera frames between calls."""
    def __init__(self):
        self.samples = {}
        self.pairs = {}

    def sample(self, im):
        if id(im) not in self.samples:
            small = _small(im)
            roi = _center(small)
            self.samples[id(im)] = (small, _quality(small), roi @ _Y, _tiles(roi))
        return self.samples[id(im)]

    def pair(self, ref, im):
        key = id(ref), id(im)
        if key not in self.pairs:
            _, _, y, source = self.sample(ref)
            aligned, detail = _align(y, self.sample(im)[0])
            tiles = _tiles(aligned) if not detail["issue"] else None
            diff = _diff(source, tiles) if tiles is not None else None
            self.pairs[key] = (tiles, detail, diff)
        return self.pairs[key]


def analyze(reference, candidate, *, previous=None, confirmed=None):
    """Return a JSON-safe verdict, Chinese reason and numeric evidence.

    previous is the *preceding highlighted film*, not the preceding video
    frame. confirmed is the same target after confirmation, from the same
    video feed. Missing controls must be None. Invalid image contracts raise
    TypeError or ValueError before the comparison.
    """
    return _analyze(_Window(), reference, candidate, previous, confirmed)


def _analyze(window, reference, candidate, previous=None, confirmed=None):
    inputs = {"reference": reference, "candidate": candidate}
    if previous is not None:
        inputs["previous"] = previous
    if confirmed is not None:
        inputs["confirmed"] = confirmed
    _check(inputs)
    quality = {k: window.sample(im)[1] for k, im in inputs.items()}
    labels, frozen, standby, live_ids = {}, [], [], {}
    for k, im in inputs.items():
        info = im.info.get("gfx_live")
        if isinstance(info, dict):
            if info.get("origin") in ("SIM", "REPLAY", "USB"):
                labels[k] = info["origin"]
                if type(info.get("seq")) is int and type(info.get("elapsed_s")) in (float, int):
                    live_ids[k] = (labels[k], info["seq"], info["elapsed_s"])
            if info.get("freeze_candidate") is True:
                frozen.append(k)
            if info.get("standby") is True:
                standby.append(k)
    details, controls = {}, {}
    metrics = {"version": VERSION, "quality": quality, "alignment": details, "controls": controls,
               "origins": labels, "freeze_candidates": frozen, "standby": standby}
    if standby:
        return _result("incomparable", _ROLES[standby[0]]+"来自视频源的等待画面，请先确认已收到取景。", metrics)
    if len(set(labels.values())) > 1:
        return _result("incomparable", "这组帧混用了实时、回放或模拟来源，请选同一视频源。", metrics)
    for zone, label in (("center", "中央"), ("left", "左侧"), ("right", "右侧")):
        if (quality["candidate"]["dark"][zone] >= .94
                and quality["reference"]["lit"][zone] >= .60):
            metrics["black_region"] = zone
            return _result("black", f"候选{label}取景区几乎全黑，请保留现场并检查信号、遮挡与曝光。", metrics)
    if quality["candidate"]["dark_fraction"] >= .94:
        return _result("incomparable", "基准也很暗，无法区分黑屏、低照度或遮挡。", metrics)
    if min(reference.size) < 24:
        return _result("incomparable", "分辨率太低，无法核对画面结构。", metrics)
    for k, q in quality.items():
        if q["contrast"] < 8 or q["clipped"] > .70 or q["dark_fraction"] >= .94:
            return _result("incomparable", _ROLES[k]+"帧缺少可辨的明暗结构，请核对标靶和曝光。", metrics)

    tiles = {}
    for key in list(inputs)[1:]:
        tiles[key], detail, diff = window.pair(reference, inputs[key])
        details[key] = detail.copy()
        if detail["issue"]:
            return _result("incomparable", _ROLES[key]+"帧与基准的构图或纹理变化过大，请保持机位和场景稳定。", metrics)
        if key == "candidate":
            metrics.update(diff)
        else:
            controls[key] = {"vs_reference": diff, "vs_candidate": _diff(tiles[key], tiles["candidate"])}
        if _exposure(diff, quality["reference"], quality[key]):
            details[key]["issue"] = "exposure"
            return _result("incomparable", _ROLES[key]+"帧与基准的亮度不稳定或差异主要来自明暗，请核对曝光和光源。", metrics)
    if frozen:
        return _result("inconclusive", "视频源提示可能重复帧，静止标靶也会出现此提示。请先核实画面是否更新。", metrics)
    if ("candidate" in live_ids and
            any(live_ids.get(key) == live_ids["candidate"] for key in controls)):
        return _result("inconclusive", "候选与对照使用同一采集帧，请分别记录高亮和确认后的画面。", metrics)
    if _near(metrics):
        return _result("near_reference", "候选接近基准，未见明显的整体颜色变化。", metrics)
    if not _distinct(metrics):
        return _result("inconclusive", "变化较弱或仅限少量区域，无法可靠区分颜色和亮度变化。", metrics)
    if len(controls) == 2:
        separation = _diff(tiles["previous"], tiles["confirmed"])
        metrics["control_separation"] = separation
    for key, pairs in controls.items():
        near = pairs["vs_candidate"]
        if not _near(near):
            continue
        clear = _distinct(pairs["vs_reference"]) and metrics["chroma"] - near["chroma"] >= 3
        if len(controls) == 2:
            alt = controls["confirmed" if key == "previous" else "previous"]["vs_candidate"]
            clear &= (_distinct(metrics["control_separation"]) and _distinct(alt)
                      and alt["chroma"] - near["chroma"] >= 3)
        if not clear:
            return _result("inconclusive", "对照之间或与候选的颜色差别太小，无法确定更接近哪一种。", metrics)
        if key == "previous":
            return _result("matches_previous", "候选接近前一高亮，可能保留了上一种颜色。请换一个起点复核。", metrics)
        return _result("matches_confirmed", "候选接近确认后的目标画面。仍需从另一原生滤镜起点交叉核对。", metrics)
    return _result("color_changed", "候选有明显颜色变化，尚无法归因到指定滤镜。请核对白平衡和对照帧。", metrics)


def analyze_burst(reference, candidates, *, previous=None, confirmed=None):
    """Check a short fixed set of 3–9 frames. Never consume a live iterator.

    A black observation is surfaced even if it occurs only mid-burst. For a
    positive association, all verdicts must agree and every frame must be
    near the first and the preceding frame. No averaging across transitions.
    """
    if not isinstance(candidates, (list, tuple)) or not 3 <= len(candidates) <= 9:
        raise ValueError("请提供同一高亮停稳后的 3 至 9 张连续帧列表")
    window = _Window()
    results = [_analyze(window, reference, frame, previous, confirmed)
               for frame in candidates]
    codes = [r["verdict"] for r in results]
    total = len(candidates)
    burst = {"count": total, "verdicts": codes, "stable": False}

    def result(index, code=None, reason=None):
        sample = results[index]
        burst["sample"] = index+1
        return _result(code or sample["verdict"], reason or sample["reason"],
                       {**sample["metrics"], "burst": burst})

    if "black" in codes:
        n = codes.index("black")
        return result(n, "black", f"第 {n+1} 帧首次观察到近黑画面，共 {codes.count('black')}/{total} 帧。请保留现场。")
    if "incomparable" in codes:
        n = codes.index("incomparable")
        return result(n, "incomparable", f"第 {n+1} 帧不可比。"+results[n]["reason"])
    if len(set(codes)) != 1:
        return result(total-1, "inconclusive", "连续帧判定不一致，可能仍在切换。请保留这段记录。")
    if codes[0] == "inconclusive":
        return result(total-1)
    last_seq = None
    for i, frame in enumerate(candidates):
        info = frame.info.get("gfx_live")
        seq = info.get("seq") if isinstance(info, dict) else None
        if type(seq) is int:
            if last_seq is not None and seq <= last_seq:
                return result(i, "inconclusive", "连续帧序号重复或倒退，无法确认画面已更新。")
            last_seq = seq
        if i:
            for j in ((0,) if i == 1 else (0, i-1)):
                check = _analyze(window, candidates[j], frame)
                if check["verdict"] != "near_reference":
                    burst["drift_pair"] = [j+1, i+1]
                    code = "incomparable" if check["verdict"] == "incomparable" else "inconclusive"
                    return result(i, code, f"第 {j+1} 和 {i+1} 帧之间画面仍在变化，暂不归因。")
    burst["stable"] = True
    return result(total-1)
