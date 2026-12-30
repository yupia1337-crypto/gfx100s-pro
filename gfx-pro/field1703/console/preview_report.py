"""Bounded 0.17.03 PREVIEW decoding. Standard library only, no UI or device enumeration."""
from collections import Counter, defaultdict
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HOME = Path(__file__).resolve().parent
LEGACY = HOME.parents[1]/"field17"
VERSION = "0.17.03"
_spec = spec_from_file_location("_gfxp17_bb_pages", LEGACY/"video/video_report.py")
pages17 = module_from_spec(_spec)
_spec.loader.exec_module(pages17)

MODES = ("SAFE", "A", "B")
CHOICES = MODES + ("50%", "75%", "100%", None, "未知项")
ACTIONS = ("试选", "提交", "取消", "未确认，转到信息行", "菜单已关闭",
           "子列表不符", "任务或嵌套存储不符", "读表应用中", "非法项目")
PHASES = (None, "收到试选", "列表或撤销条件不满足", "已登记", "已进入取景门控",
          "曲线已写入", "仅矩阵已写入", "曲线与矩阵均已写入")
FILMS = (None, "RA", "FC", "W+")
TRACE = (None, "原始取景回调到达", "试选匹配", "结束时尚未见取景回调",
         "列表不符或已关闭", "BACK 取消", "拨轮位置改变", "备份无效",
         "刷新已排队", "已请求刷新", "切走或清空", "其他拒绝",
         "试选结束后回调才到达", "取景入口无有效游标", "跳过本次主动刷新",
         "工作底片切换失败或受限", "高亮结束仍未就绪", "临时独立表不可用，退回投影",
         "已取出目标临时 SD 表指针")
GP_REASONS = (None, "文件与保存词干的盘符冲突", "文件的本地盘符无法核实",
              "保存词干缺失或盘符无效", "保存路由超出已知范围", "文件盘符与路由不符",
              "特殊命名未通过 DCF 核对", "本地文件名与路由相符，采用兼容分支")


def decode(a, b):
    """Decode only new kind-6 subtypes. None means unknown or malformed."""
    if type(a) is not int or type(b) is not int or not 0 <= b < 2048:
        return None
    mode, level = b & 3, (b >> 2) & 3
    if mode == 3 or level == 3:
        return None
    state = dict(mode=MODES[mode], level=50+25*level)
    if a == 10:
        action, choice = b >> 7, (b >> 4) & 7
        if not ((action <= 7 and choice < 6) or (2 <= action <= 8 and choice == 7)):
            return None
        matches = None
        if action == 1:
            matches = choice == (mode if choice < 3 else level + 3)
        return dict(state, event=action, choice=choice, target=CHOICES[choice],
                    label=ACTIONS[action], matches=matches)
    if a == 11:
        film, stage = (b >> 4) & 3, (b >> 6) & 7
        if not film or not 1 <= stage <= (4,5,7)[mode]:
            return None
        return dict(state, stage=stage, film=FILMS[film], nonstd=bool(b & 512),
                    custom=bool(b & 1024), label=PHASES[stage])
    if a == 12:
        film, code = (b >> 4) & 3, b >> 6
        if not film or not 1 <= code < len(TRACE) or (code >= 15 and mode != 2):
            return None
        return dict(state, code=code, film=FILMS[film], label=TRACE[code])
    return None


def _trials(rows, events, sequences):
    """Group within one BB stream only. Boundaries are observations, never inferred OKs."""
    by_seq = {e["seq"]: e for e in events}
    trials, previous, active, native = [], None, None, None
    for row in rows:
        seq = row["seq"]
        if previous and (row["block"] > previous["block"] + 1
                         or not pages17._ordered(previous, row) or row["lost"] != previous["lost"]):
            active = native = None
        previous = row
        if sequences[seq] != 1:
            active = native = None
            continue
        if row["kind"] == 5:
            group, value = divmod(row["b"], 256)
            if row["a"] in (1, 2):
                native = None
            if row["a"] == 2 and active and active["close_seq"] is None:
                active["close_seq"] = seq
                active["to_close_ms"] = ((row["tick10"] - active["tick10"]) & pages17.U32) * 10
            if row["a"] == 1:
                active = None
            if row["a"] == 4:
                if group == 0x451 and value < 32:
                    # The last highlighted built-in row, never a claim about the displayed colour.
                    native = dict(seq=seq, value=value)
                    active = None
                elif group != 0x451:
                    native = None
                if active and group in (0x451, 0x454, 0x7D9):
                    want = FILMS.index(active["film"]) + (0x90 if group == 0x7D9 else 31)
                    if group == 0x454 or (group == 0x7D9) != active["custom"] or value != want:
                        active = None
            continue
        if row["kind"] != 6 or row["a"] not in (10, 11, 12):
            continue
        e = by_seq.get(seq)
        if e is None or e["a"] == 10:
            active = native = None
            continue
        key = ("film", "mode", "level")
        if active and any(active[k] != e[k] for k in key):
            active = None
        stage = e.get("stage")
        if stage == 1 or (stage == 3 and (not active or active["registered_seq"] is not None)):
            active = {k: e[k] for k in (*key, "seq", "tick10", "block", "origin", "session")}
            active.update(stages=[], codes=[], registered_seq=None, close_seq=None, to_close_ms=None,
                          end_seq=None, trace=[], boundary="start" if stage == 1 else "registration",
                          custom=e["custom"], nonstd=e["nonstd"], native=native if not e["custom"] else None,
                          request_seq=None, match_seq=None, request_to_match_ms=None, pointer_seq=None)
            trials.append(active)
        if not active:
            continue
        if stage:
            if (active["close_seq"] is not None or active["end_seq"] is not None
                    or active["custom"] != e["custom"]):
                active = None
                continue
            active["stages"].append(stage)
            if stage == 3:
                active["registered_seq"] = seq
            if stage == 2:
                active["end_seq"] = seq
        else:
            code = e["code"]
            # A restore refusal can be logged immediately after the clear reason.
            restore = (code == 15 and active["trace"] and active["trace"][-1]["seq"] == seq-1
                       and active["trace"][-1]["code"] in (4,5,6,7,10,11))
            # The menu reports 5/2 first, then revokes an unready cursor.
            # Only its immediate pending-close observation belongs to that trial.
            pending_close = (code == 16 and active["close_seq"] == seq-1 and not active["end_seq"]
                             and active["stages"] in ([1,3],[3]) and not active["codes"])
            if ((active["close_seq"] or active["end_seq"]) and (code in (2, 8, 9) or code >= 15)
                    and not restore and not pending_close):
                # A raw entry (1) can still precede a late or invalid callback (12/13).
                continue
            if code >= 15:
                # Keep orphan records visible, never as evidence from a different highlight.
                if (code in active["codes"] or not active["registered_seq"]
                        or not restore and any(c in active["codes"] for c in (4,5,6,7,11,16))):
                    continue
                if code == 18:
                    if not active["match_seq"] or any(c in active["codes"] for c in (15,17)):
                        continue
                    active["pointer_seq"] = seq
                e["trial_seq"] = active["seq"]
            if code == 9 and not active["request_seq"]:
                active["request_seq"] = seq
            if code == 2 and active["registered_seq"] and not active["match_seq"]:
                active["match_seq"] = seq
                if active["request_seq"]:
                    start = by_seq[active["request_seq"]]["tick10"]
                    active["request_to_match_ms"] = ((row["tick10"]-start) & pages17.U32)*10
            active["codes"].append(code)
            active["trace"].append(dict(seq=seq, code=code, label=e["label"]))
            if code in (3, 10, 12, 15, 16) and active["end_seq"] is None:
                active["end_seq"] = seq
    return trials


def _summary(origin, sid, rows):
    notices, events, gp_events = [], [], []
    sequences = Counter(r["seq"] for r in rows)
    if any(n > 1 for n in sequences.values()):
        notices.append("序号冲突，排除重复序号")
    if rows[0]["block"] != sid:
        notices.append("缺会话首块")
    for left, right in zip(rows, rows[1:]):
        if right["block"] > left["block"]+1 or not pages17._ordered(left, right):
            notices.append("缺页或跨页序号、计时、丢弃数不连续")
            break
    lost = max(r["lost"] for r in rows)
    if lost:
        notices.append(f"累计丢弃 {lost} 条，类型未知")
    scrolls, legacy = [0,0,0], 0
    tone, matrix = 0, 0
    live_routes = []
    for row in rows:
        if sequences[row["seq"]] != 1:
            continue
        k, a, b = row["kind"], row["a"], row["b"]
        if k == 11:
            if (a, b) == (6, 8):
                gp_events.append(dict(row, label="W08 · 文件归属未核实"))
            elif (a, b) == (7, 1):
                gp_events.append(dict(row, label="保存类型 0 → 0"))
            elif a == 9:
                if 1 <= b < len(GP_REASONS):
                    gp_events.append(dict(row, label=GP_REASONS[b]))
                else:
                    notices.append(f"#{row['seq']} 非法 11/9 值，已排除")
        if k == 5 and a == 4 and b >> 8 in (0x451,0x454) and 32 <= b & 255 <= 34:
            scrolls[(b&255)-32] += 1
        if k != 6:
            continue
        if a == 1 and 32 <= b <= 34:
            legacy += 1
        if a == 5 and 0 <= b <= 6:
            live_routes.append(dict(seq=row["seq"], mode=b))
        if a == 6 and 1 <= b <= 4:
            matrix += 1
        if a == 7 and 1 <= b <= 4:
            tone += 1
        if a in (10,11,12):
            info = decode(a,b)
            if info is None:
                notices.append(f"#{row['seq']} 非法 6/{a} 值，已排除")
                continue
            if info.get("matches") is False:
                notices.append(f"#{row['seq']} 提交目标与实测值有差异")
            events.append(dict(row, **info))
    last = events[-1] if events else {}
    trials = _trials(rows, events, sequences)
    unmatched = [e["seq"] for e in events if e.get("code",0) >= 15 and "trial_seq" not in e]
    if unmatched:
        notices.append(f"{len(unmatched)} 条 B 模式明细未能在同次试选中核实，仅列原始事件")
    attributed = Counter(c for t in trials for c in t["codes"] if c >= 15)
    stage_counts = Counter(e["stage"] for e in events if e["a"] == 11)
    registered = stage_counts[3] if stage_counts else legacy
    codes = Counter(e["code"] for e in events if e["a"] == 12)
    return (dict(origin=origin, session=sid, rows=len(rows), lost=lost,
                 scrolls=scrolls, registered=registered, tone=tone, matrix=matrix,
                 registered_by="6/11" if stage_counts else "6/1",
                 stage_registered=stage_counts[3], legacy_registered=legacy,
                 gp_events=gp_events,
                 trials=trials, live_entries=codes[1], matches=codes[2],
                 matched_trials=sum(t["match_seq"] is not None for t in trials),
                 live_routes=live_routes, unpaired=unmatched, base_limited=attributed[15],
                 not_ready=attributed[16], projected_fallback=attributed[17], pointers=attributed[18],
                 queued=codes[8], requested=codes[9], late=codes[12], trace_events=sum(codes.values()),
                 live_writes=tone+matrix, preview_events=len(events),
                 mode=last.get("mode"), level=last.get("level"),
                 partial=bool(notices), warnings=notices), events)


def _empty(status="no_logs", warning=None):
    return dict(status=status, partial=bool(warning), warnings=[warning] if warning else [],
                tool_version=VERSION, sessions=[], events=[], bad_blocks=[], valid_pages=0, pointers=0,
                 registered=0, legacy_registered=0, stage_registered=0, live_writes=0,
                 summary=warning or "未取得 BB，预览模式未知")


def analyze_pages(pages):
    blocks, bad, notices = {}, set(), []
    for name, raw in pages.items():
        match = pages17.FILENAME.fullmatch(name) if isinstance(name,str) else None
        if not match:
            continue
        block = int(match[1])
        if block in blocks:
            bad.add(block)
        blocks[block] = raw
        if len(blocks) > pages17.MAX_BLOCK:
            return _empty("invalid","BB 文件数量超限")
    if not blocks:
        return _empty()
    groups = defaultdict(list)
    for block in sorted(blocks):
        if block in bad:
            continue
        try:
            rows = pages17._page(block,blocks[block])
        except ValueError:
            bad.add(block)
            continue
        groups[rows[0]["origin"],rows[0]["session"]].extend(rows)
    if bad:
        notices.append(f"已排除 {len(bad)} 页空白、冲突或损坏的 BB")
    if min(blocks)!=1 or max(blocks)!=len(blocks):
        notices.append("选入的 BB 不完整，仅按可见记录判断")
    if len({origin for origin,_ in groups}) > 1:
        notices.append("同时含机身和模拟来源，按来源分列")
    sessions, events = [], []
    for (origin,sid), rows in sorted(groups.items()):
        info, batch = _summary(origin, sid, rows)
        sessions.append(info)
        events.extend(batch)
        notices.extend(f"{origin} S{sid} {message}" for message in info["warnings"])
    lines = []
    for origin, label in pages17.ORIGINS.items():
        same = [s for s in sessions if s["origin"]==origin]
        if not same:
            continue
        s = same[-1]
        observed = f"实际 {s['mode']} · 预览 {s['level']}%" if s["mode"] else "实际模式未观测"
        if s["stage_registered"]:
            observed += f" · 登记 {s['stage_registered']} 次"
            if not s["trace_events"]:
                observed += " · 无 6/12 取景明细"
            else:
                observed += f" · 匹配 {s['matched_trials']} · 取表指针 {s['pointers']}"
        lines.append(f"{label} S{s['session']} 末次记录　{observed}")
    return dict(status="preview" if events else "no_preview" if sessions else "invalid",
                tool_version=VERSION, warnings=notices, partial=bool(notices),
                sessions=sessions, events=events, valid_pages=len(blocks)-len(bad),
                bad_blocks=sorted(bad), summary="。".join(lines) or "未取得完整 BB 页",
                registered=sum(s["registered"] for s in sessions),
                legacy_registered=sum(s["legacy_registered"] for s in sessions),
                stage_registered=sum(s["stage_registered"] for s in sessions),
                pointers=sum(s["pointers"] for s in sessions),
                live_writes=sum(s["live_writes"] for s in sessions))


def analyze(directory):
    """Read only immediate BB files in a local archive. No links or volume search."""
    if not directory:
        return _empty()
    path = Path(directory).absolute()
    if path.drive.lower() != HOME.drive.lower() or ".." in path.parts:
        return _empty("invalid","请在本机项目所在盘选择归档")
    try:
        if any(p.is_symlink() or p.is_junction() for p in (*reversed(path.parents),path)):
            return _empty("invalid","日志路径重定向，已停止读取")
        if not path.is_dir():
            return _empty()
        pages = {}
        for p in path.iterdir():
            if not pages17.FILENAME.fullmatch(p.name):
                continue
            if len(pages)>=pages17.MAX_BLOCK*2:
                return _empty("invalid","BB 文件数量超限")
            pages[p.name]=b""
            try:
                if p.is_symlink() or p.is_junction() or not p.is_file():
                    continue
                with p.open("rb") as stream:
                    pages[p.name]=stream.read(pages17.MAX_PAGE+1)
            except OSError:
                continue
        return analyze_pages(pages)
    except (ValueError,OSError,RuntimeError):
        return _empty("invalid","无法读取本机归档")
