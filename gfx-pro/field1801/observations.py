"""0.18.01 · read-only BB observations for the local experiment library.

observe(path) accepts a copied GFXLOG or its parent. A preview's identity within
an archive is (source, session, trial), where trial is its first observed BB
sequence. VIDEO and 6/13 selector events have their own seq and no trial.
mode is always the raw SAFE/A/B family. profile is B120/B300 only with
explicit evidence, and RESET is a command, never a persistent mode.
Neither clock nor sequence is a cross-session join key. pointer means an
attributed 6/12/18 only. Whether
the display changed, a recording started or a file exists needs other evidence.

SPDX-License-Identifier: GPL-2.0-only
"""
from collections import Counter, defaultdict
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def _reader():
    # The same PREVIEW and VIDEO readers as field1703/console/inspect_session.
    # Skip the GUI, photo and GP collectors. Do not alter the caller's imports.
    filename = ROOT / "field1703/console/preview_report.py"
    spec = spec_from_file_location("_gfxp18_bb_preview", filename)
    module = module_from_spec(spec)
    previous = sys.dont_write_bytecode
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


_preview = _reader()
_video = _preview.pages17

# 0.18.00 preview_notes.md. These replace the immediate request (9) or
# pending cancellation (16) for the purposes of the legacy pairing rules.
_DWELL = {
    19: (9, "B120", "120 ms 等待后请求刷新"),
    20: (9, "B300", "300 ms 等待后请求刷新"),
    21: (16, "B120", "120 ms 方案已就绪，刷新请求前退出"),
    22: (16, "B300", "300 ms 方案已就绪，刷新请求前退出"),
}

# 6/12. The old 18 is still the only observed candidate pointer return.
_ROUTE = {
    23: ("enable", "启用并绑定候选成功"),
    24: ("enable", "启用被原生或输出条件拒绝"),
    25: ("enable", "启用未能绑定候选或状态不符"),
    26: ("select", "进入试选选表"),
    27: ("select", "选表成功"),
    28: ("select", "选表未通过，返回原生路径"),
    29: ("fetch", "进入候选取表"),
    30: ("fetch", "取表时已有常规表或通道冲突"),
    31: ("fetch", "取表时发现候选已过期或无效"),
}
_STEPS = {"enable": "启用", "select": "选表", "fetch": "取表"}
_BLOCKED = {24, 25, 28, 30, 31}


def decode_note(b):
    """Decode the packed b of 6/12 only. Keep all six low bits out of code."""
    if type(b) is not int or not 0 <= b < 2048:
        return None
    code, state = divmod(b, 64)
    if code <= 18:
        return _preview.decode(12, b)
    if state & 3 != 2:
        return None
    # Let the existing decoder validate the complete low six bits.
    meta = _preview.decode(12, (1 << 6) | state)
    if not meta:
        return None
    label = _DWELL[code][2] if code in _DWELL else _ROUTE[code][1]
    return dict(meta, code=code, label=label)


def diagnose(trial):
    """First *observed* refusal and first missing evidence, separately.

    Each code is recorded once per highlight, not once per frame. Later
    successes and an earlier refusal can therefore coexist legitimately.
    """
    seen = []
    for entry in trial["trace"]:
        code = entry["code"]
        if code in _ROUTE:
            seen.append(dict(entry, step=_ROUTE[code][0]))
        elif code == 18 and trial["pointer_seq"] == entry["seq"]:
            seen.append(dict(entry, step="fetch"))
    first = next((e for e in seen if e["code"] in _BLOCKED), None)
    positive = (23, 26, 27, 29, 18)
    cursor = 0
    for entry in seen:
        if cursor < len(positive) and entry["code"] == positive[cursor]:
            cursor += 1
    missing = positive[cursor] if cursor < len(positive) else None
    pointer = trial["pointer_seq"] is not None
    if first:
        status = "recovered" if pointer and trial["pointer_seq"] > first["seq"] else "interrupted"
        label = f"首次可见中断在{_STEPS[first['step']]} #{first['seq']}，{first['label']}"
        required = {"enable": (), "select": (23, 26), "fetch": (23, 26, 27, 29)}
        previous = tuple(e["code"] for e in seen if e["seq"] < first["seq"])
        if previous[:len(required[first["step"]])] != required[first["step"]]:
            label += "。前序环节证据不足"
        if pointer:
            label += f"。同次高亮另见候选取表 #{trial['pointer_seq']}"
    elif pointer:
        status, label = "returned", f"已取到候选表 #{trial['pointer_seq']}，屏幕效果待核实"
        if missing is not None:
            label += "。完整顺序证据不足"
    elif trial["mode"] != "B":
        status, label = "not_applicable", "此模式不使用 B 候选表诊断"
    elif trial["match_seq"] is None:
        status, label = "insufficient", "未见同次试选匹配，证据不足"
    else:
        wanted = {23: "启用结果", 26: "选表入口", 27: "选表结果", 29: "取表入口", 18: "候选取表结果"}
        status, label = "insufficient", f"未见{wanted[missing]}，证据不足"
    return dict(status=status, first_break=first, missing_code=missing,
                events=seen, label=label, complete=missing is None)


def _read_pages(folder):
    """Take one bounded snapshot for both parsers, following no redirects."""
    if not folder:
        return {}
    path = Path(folder)
    if ".." in path.parts or (path.drive and path.drive.lower() != ROOT.drive.lower()):
        return {}
    path = path.absolute()
    if path.drive.lower() != ROOT.drive.lower():
        return {}
    if any(p.is_symlink() or p.is_junction() for p in (*reversed(path.parents), path)):
        return {}
    child = path / "GFXLOG"
    if path.name.upper() != "GFXLOG" and not child.is_symlink() and not child.is_junction() and child.is_dir():
        path = child
    if not path.is_dir():
        return {}
    pages = {}
    for entry in path.iterdir():
        if not _video.FILENAME.fullmatch(entry.name):
            continue
        if len(pages) >= _video.MAX_BLOCK * 2:
            return {}
        # Keep a bad page in the batch, so it can mark a gap or duplicate.
        pages[entry.name] = b""
        try:
            if entry.is_symlink() or entry.is_junction() or not entry.is_file():
                continue
            with entry.open("rb") as stream:
                pages[entry.name] = stream.read(_video.MAX_PAGE + 1)
        except OSError:
            continue
    return pages


def _reason(trial, stage, seq):
    """Preserve the specific result even when followed by a generic clear."""
    for codes in ((15, 16, 17, 18, 21, 22), (3, 4, 5, 6, 7, 11, 12, 13, 14), (19, 20)):
        for detail in reversed(trial["trace"]):
            if detail["code"] in codes:
                return detail["label"], detail["code"], detail["seq"]
    return _preview.PHASES[stage], None, seq


def _selector(b):
    # 6/13 can carry the same b as a 6/10 strength event.
    action, choice, level, mode = b >> 7, (b >> 4) & 7, (b >> 2) & 3, b & 3
    if not 0 <= action <= 7 or choice not in (3, 4, 5) or level == 3 or mode == 3:
        return None
    if action == 1 and (mode != 2 or (choice == 5 and level != 2)):
        return None
    target = ("B120", "B300", "RESET")[choice-3]
    applied = ("B" if choice == 5 else target) if action == 1 else None
    return dict(kind="profile", mode=_preview.MODES[mode], level=50+25*level,
                event=action, choice=choice, target=target, profile=applied,
                reason=f"{target} · {_preview.ACTIONS[action]}", film=None,
                trial=None, stage=None, pointer=None)


def _opening_after_registration(timeline):
    """UI polling can first see OPEN after focus, before the first refresh.

    Only accept a matching 1 -> highlighted row -> 3, then optional matching
    selection/read request and ACTIVE. Any other event retains the reset.
    The legacy trial reader still checks continuity and loss at each row.
    """
    tail = timeline[-7:-1]  # excludes the OPEN observation
    if tail and (tail[-1]["kind"], tail[-1]["a"], tail[-1]["b"]) == (2, 0, 0):
        tail.pop()
    read = tail.pop()["b"] if tail and (tail[-1]["kind"], tail[-1]["a"]) == (7, 1) else None
    film = tail.pop()["b"] if tail and (tail[-1]["kind"], tail[-1]["a"]) == (6, 1) else None
    if len(tail) < 3:
        return False
    intent, focus, registered = tail[-3:]
    if [(r["kind"], r["a"]) for r in tail[-3:]] != [(6, 11), (5, 4), (6, 11)]:
        return False
    base = intent["b"]
    tag = (base >> 4) & 3
    expected = (0x7D990 if base & 1024 else 0x4511F) + tag
    return (base < 2048 and base & 3 == 2 and base & 12 != 12 and tag != 0
            and (base >> 6) & 7 == 1 and registered["b"] == base + 128
            and focus["b"] == expected and film in (None, 31+tag) and read in (None, 9+tag))


def _group(rows, session, archive_partial):
    """Adapt only the new fields, retaining the console's trial boundaries."""
    counts = Counter(r["seq"] for r in rows)
    timeline, events, output = [], [], []
    warnings = list(session["warnings"])
    extended = any(r["kind"] == 6 and r["a"] == 12 and r["b"] >> 6 in _ROUTE
                   and decode_note(r["b"]) for r in rows)
    raw_codes, selections = {}, {}
    selected = previous = None
    menu_open = False
    for row in rows:
        seq, a, b = row["seq"], row["a"], row["b"]
        if previous and (row["block"] > previous["block"]+1 or row["lost"] != previous["lost"]
                         or not _video._ordered(previous, row)):
            selected = None
        previous = row
        timeline.append(row)
        if counts[seq] != 1:
            selected = None
            continue
        if extended and row["kind"] == 5 and a in (1, 2):
            if a == 1 and not b and not menu_open and _opening_after_registration(timeline):
                # Keep the seq/tick/loss in the private pairing timeline only.
                timeline[-1] = dict(row, a=0)
            menu_open = a == 1
        if extended and ((row["kind"] == 5 and a in (5, 6, 7, 8)) or
                         (row["kind"] == 9 and a in (1, 2)) or
                         ((row["kind"], a) == (6, 4) and b != 0) or
                         row["kind"] in (11, 15) or (row["kind"], a) == (7, 5)):
            # A store request, cancel, shutter, save or published SD table
            # ends attribution. An intervening 6/4 query alone is not a shot.
            timeline[-1] = dict(row, kind=6, a=10)
            continue
        if row["kind"] != 6 or a not in (10, 11, 12, 13):
            continue
        if a == 13:
            # A selector resets the pairing state. Do not present a new row
            # as a legacy strength event, even when its numeric value agrees.
            timeline[-1] = dict(row, a=10)
            meta = _selector(b)
            if meta:
                output.append(dict(row, **meta))
                if meta["event"] == 1:
                    selected = (meta["profile"], seq)
            else:
                selected = None
                warnings.append(f"#{seq} 无效的 6/13")
            continue
        if a == 12:
            meta = decode_note(b)
            code = b >> 6
            if meta and code in _DWELL:
                raw_codes[seq] = code
                meta["code"] = _DWELL[code][0]
        else:
            meta = _preview.decode(a, b)
        if not meta or meta.get("matches") is False:
            selected = None
            warnings.append(f"#{seq} 无效或不一致的 6/{a}")
            continue
        if a == 10 and meta["event"] == 1 and meta["choice"] < 3:
            selected = (meta["mode"], seq)
        if selected and not selected[0].startswith(meta["mode"]):
            selected = None
        if a == 11:
            selections[seq] = selected
        events.append(dict(row, **meta))

    trials = _preview._trials(timeline, events, counts)
    assigned = {entry["seq"] for trial in trials for entry in trial["trace"]}
    if any(e["a"] == 12 and e["b"] >> 6 >= 15 and e["seq"] not in assigned for e in events):
        warnings.append("有未能归入试选的 B 模式事件")
    phases = [e for e in events if e["a"] == 11]
    positions = {e["seq"]: i for i, e in enumerate(phases)}
    for trial in trials:
        index = positions[trial["seq"]]
        observed = phases[index:index + len(trial["stages"])]
        if (not observed or [e["stage"] for e in observed] != trial["stages"]
                or any(e[k] != trial[k] for e in observed for k in ("film", "mode", "level", "custom"))):
            raise ValueError("试选阶段与控制台原始序号不符")
        last = observed[-1]
        if extended:
            hit = trial["match_seq"]
            valid = []
            for entry in trial["trace"]:
                if entry["code"] in _ROUTE and (not hit or entry["seq"] <= hit):
                    warnings.append(f"#{entry['seq']} 未见同次匹配，排除候选路径事件")
                else:
                    valid.append(entry)
            trial["trace"] = valid
        profile, profile_seq = selections[trial["seq"]] or (None, None)
        observed_profiles = set()
        for entry in trial["trace"]:
            code = entry["code"] = raw_codes.get(entry["seq"], entry["code"])
            if code in _DWELL:
                profile, profile_seq = _DWELL[code][1], entry["seq"]
                observed_profiles.add(profile)
            elif code == 9:
                profile, profile_seq = trial["mode"], entry["seq"]
                observed_profiles.add(profile)
        trial["codes"] = [e["code"] for e in trial["trace"]]
        reason, code, seq = _reason(trial, last["stage"], last["seq"])
        conflict = (len(observed_profiles) > 1 or
                    (trial["request_seq"] and {21, 22}.intersection(trial["codes"])))
        if conflict:
            warnings.append(f"#{trial['seq']} 同一次试选的延迟事件矛盾")
            reason, code, seq = "延迟事件矛盾，保留原始顺序", None, trial["seq"]
            profile = profile_seq = trial["pointer_seq"] = None
        # Original archives keep their exact JSON and Ledger import identity.
        if extended and trial["mode"] == "B" and not conflict:
            result = trial["diagnostic"] = diagnose(trial)
            if result["events"] or trial["match_seq"]:
                reason = result["label"]
                ref = result["first_break"] or next(
                    (e for e in result["events"] if e["code"] == 18), None)
                if ref:
                    code, seq = ref["code"], ref["seq"]
                else:
                    code, seq = None, trial["match_seq"]
        output.append(dict(
            trial, kind="preview", trial=trial["seq"], profile=profile, profile_seq=profile_seq,
            lost=observed[0]["lost"],
            stage=last["stage"], stage_seq=last["seq"], stage_seqs=[e["seq"] for e in observed],
            reason=reason, reason_code=code, reason_seq=seq,
            pointer=trial["pointer_seq"] is not None, displayed=None,
        ))
    for row in output:
        row.update(source=session["origin"], partial=bool(warnings), warnings=warnings,
                   session_lost=session["lost"], archive_partial=archive_partial or bool(warnings))
    return output


def _decode_pages(pages):
    """Use exactly the same validated BB pages for preview and VIDEO."""
    video = _video.analyze_pages(pages)
    if not video["sessions"]:
        return []
    groups = defaultdict(list)
    bad = set(video["bad_blocks"])
    accepted = {int(m[1]): raw for name, raw in pages.items()
                if isinstance(name, str) and (m := _video.FILENAME.fullmatch(name))
                and int(m[1]) not in bad}
    for block in sorted(accepted):
        rows = _video._page(block, accepted[block])
        groups[rows[0]["origin"], rows[0]["session"]].extend(rows)
    observations = []

    sessions = {(s["origin"], s["session"]): s for s in video["sessions"]}
    for key, session in sessions.items():
        observations.extend(_group(groups[key], session, video["partial"]))
    for e in video["events"]:
        session = sessions[e["origin"], e["session"]]
        # Retain the original subtype, value, seq and decoded labels. In
        # particular 17/7 is only the resolution selection, even in CAMERA.
        observations.append(dict(
            e, kind="video", source=e["origin"], trial=None, film=None, mode=None,
            stage=None, pointer=None, reason=e["label"], recording=None,
            partial=session["partial"], warnings=session["warnings"],
            session_lost=session["lost"], archive_partial=video["partial"],
        ))
    return sorted(observations, key=lambda row: (row["source"], row["session"], row["block"], row["seq"]))


def observe(log_dir) -> list[dict]:
    """Return JSON-compatible observations. Empty means no attributable rows."""
    try:
        pages = _read_pages(log_dir)
    except (OSError, ValueError):
        return []
    return _decode_pages(pages) if pages else []
