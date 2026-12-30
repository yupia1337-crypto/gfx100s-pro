"""0.18.00 · read-only BB observations for the local experiment library.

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


def _group(rows, session, archive_partial):
    """Adapt only the new fields, retaining the console's trial boundaries."""
    counts = Counter(r["seq"] for r in rows)
    timeline, events, output = [], [], []
    warnings = list(session["warnings"])
    raw_codes, selections = {}, {}
    selected = previous = None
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
        if a == 12 and b >> 6 in _DWELL and b & 3 == 2:
            code = b >> 6
            alias, _, label = _DWELL[code]
            meta = _preview.decode(12, (alias << 6) | (b & 63))
            if meta:
                raw_codes[seq] = code
                meta["label"] = label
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
        if (len(observed_profiles) > 1 or
                (trial["request_seq"] and {21, 22}.intersection(trial["codes"]))):
            warnings.append(f"#{trial['seq']} 同一次试选的延迟事件矛盾")
            reason, code, seq = "延迟事件矛盾，保留原始顺序", None, trial["seq"]
            profile = profile_seq = trial["pointer_seq"] = None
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
