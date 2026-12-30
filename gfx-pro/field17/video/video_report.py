"""GFX PRO 0.17.00 · offline, read-only BB VIDEO report. Python stdlib only.
One local GFXLOG copy per call. Do not pair sessions with clips or infer REC.
SPDX-License-Identifier: GPL-2.0-only
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
import json
import os
from pathlib import Path
import re
import sys

VERSION = "0.17.00"
HEADER = "version,origin,session,block,count,seq,tick10,kind,a,b,lost"
FIELDS = HEADER.split(",")
FILENAME = re.compile(r"BB([0-9]{6})\.CSV", re.ASCII | re.IGNORECASE)
FPS = ("未知", "23.98", "24", "25", "29.97", "50", "59.94")
MAX_PAGE, MAX_BLOCK, MAX_SESSION, U32 = 1024, 9999, 256, 0xffffffff
RECORDING = "起录与文件待独立核实"
ORIGINS = {"CAMERA": "机身来源", "SIM": "模拟来源"}


def _settings(a: int, b: int) -> dict | None:
    label = ("设置快照", "S1 按下", "S2 按下", "录像屏出现")[a-12]
    action = ("settings", "s1", "s2", "screen")[a-12]
    if b == 0x4000:
        return dict(action=action, label=label, lane="unknown", movie_switch=True,
                    detail="仅见 MOVIE 开关，未取得录像界面设置")
    rec, play, rate = ((b >> i) & 7 for i in (3, 6, 9))
    if not b & 0x8000 or rec == 7 or play == 7 or rate > 4:
        return None
    mbps = (None, 50, 100, 200, 400)[rate]
    output = (None, 1, 0, 3)[(b >> 12) & 3]
    size = ("未知", "FHD", "UHD", "DCI")[b & 3]
    gate = bool(b & 4)
    switch = bool(b & 0x4000)
    out = "未知" if output is None else f"原值 {output}"
    if output == 1 and size in ("UHD", "DCI"):
        out += "（4K 设置转 FHD）"
    rate_text = f"{mbps} Mbps" if mbps else "未知"
    detail = (f"原画幅 {size} · 2880 标记{'有' if gate else '无'} · "
              f"录/放 {FPS[rec]}/{FPS[play]} · 标称 {rate_text} · 输出 {out} · "
              f"MOVIE 开关{'开' if switch else '关'}")
    return dict(action=action, label=label, detail=detail, lane="gate" if gate else "ordinary",
                movie_switch=switch, base=size, gate_selected=gate, output_raw=output,
                mbps=mbps, record_fps=FPS[rec], play_fps=FPS[play])


def _gate(a: int, b: int) -> dict | None:
    # Mirror the application's short-circuit reads. Zero may mean unread.
    r = [(b >> i) & 7 for i in (4, 7, 10, 13)]
    if 7 in r:
        return None
    flags = b & 15
    lane = "UI" if a <= 2 else "服务"
    if a in (2, 4):
        if flags != 15 or not 1 <= r[0] <= 4 or len(set(r)) != 1:
            return None
        return dict(action="forward", label=f"2880 {lane} 转交", lane="gate",
                    detail=f"四项帧率均为 {FPS[r[0]]}p，已到原调用前")
    if flags < 7 and not any(r):
        states = "/".join("是" if flags & (1 << i) else "否" for i in range(3))
        why = f"已加载表/界面/运行画幅是否 4:3 为 {states}，组合未满足"
    elif flags == 7:
        stop = next((i for i, n in enumerate(r) if not 1 <= n <= 4 or n != r[0]), None)
        if stop is None or any(r[stop+1:]):
            return None
        values = "/".join(FPS[n] if n else "未读或未知" for n in r)
        why = f"帧率条件未满足，界面录/放与运行录/放为 {values}"
    else:
        return None
    return dict(action="reject", label=f"2880 {lane} 拒绝", lane="gate", detail=why)


def decode_video(a: int, b: int) -> dict | None:
    """Decode one kind=17 pair. None denotes an invalid/unsupported pair."""
    if type(a) is not int or type(b) is not int or not (1 <= a <= 15 and 0 <= b <= 65535):
        return None
    if a >= 12:
        return _settings(a, b)
    if a in (10, 11) and b <= 1:
        side = "UI" if a == 10 else "服务"
        return dict(action="return", label=f"{side} 原调用已返回", lane="unknown",
                    detail=f"返回值{'非零' if b else '为零'}，未携带画幅或成败")
    if a in (8, 9) and b <= 2:
        side = "UI" if a == 8 else "服务"
        detail = ("已到原调用前，未记录具体画幅", "混合表", "非 4:3 路径状态不一致")[b]
        return dict(action="reject" if b else "forward", lane="ordinary",
                    label=f"普通 {side} {'拒绝' if b else '转交'}", detail=detail)
    if a == 7 and b <= 1:
        return dict(action="selection", label="画幅选择", lane="gate",
                    detail=("进入" if b else "退出")+" 2880×2160 选择状态，未表示起录请求")
    if a in (5, 6):
        rec, play = (b >> 4) & 7, (b >> 7) & 7
        if 1 <= rec <= 4 and 1 <= play <= 4 and rec != play and b == rec*16 + play*128:
            label = "切入时录放不一致" if a == 5 else "原帧率设置调用已返回"
            return dict(action="adjust", label=label, lane="gate",
                        detail=f"原录/放 {FPS[rec]}/{FPS[play]}，未验证改档结果")
    if a <= 4:
        return _gate(a, b)
    return None


def _ordered(prev, row):
    return (row["seq"] == prev["seq"]+1 and row["lost"] >= prev["lost"]
            and ((row["tick10"]-prev["tick10"]) & U32) < 0x80000000)


def _wall_event(a: int, b: int) -> bool:
    """Match the camera's GFXP_BB_WALL grammar, including packed slot reports."""
    if a == 7:
        return b < 24 and (b & 3) in (1, 2)
    if a == 8:
        return b == 0 or ((b & 0x80000001) == 1 and ((b >> 1) & 2047) <= 1024)
    lo, hi = {1:(1,6), 2:(0,2), 3:(0,1), 4:(0,3), 5:(0,1), 6:(0,6),
              10:(1,108), 11:(0,1)}.get(a, (1,0))
    return lo <= b <= hi


def _page(block: int, raw: bytes) -> list[dict]:
    """Read an intact application page only, never rescue a partial line."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_PAGE or not 1 <= block <= MAX_BLOCK:
        raise ValueError("空页、读取失败或超出上限")
    lines = raw.decode("ascii").split("\r\n")
    count = len(lines)-3
    if not 1 <= count <= 8 or lines[0] != HEADER or lines[-1]:
        raise ValueError("表头、行数或结尾异常")
    rows = []
    for line in lines[1:-1]:
        cells = line.split(",")
        if len(cells) != 11 or cells[0] != "0.09.00" or cells[1] not in ORIGINS:
            raise ValueError("版本、来源或列数异常")
        if not all(re.fullmatch(r"0|[1-9][0-9]{0,9}", x) for x in cells[2:]):
            raise ValueError("非规范数字")
        nums = list(map(int, cells[2:]))
        if max(nums) > U32:
            raise ValueError("字段溢出")
        row = dict(zip(FIELDS, [*cells[:2], *nums], strict=True))
        if row["block"] != block or row["count"] != count or not 1 <= row["session"] <= block:
            raise ValueError("页号或行数不符")
        if rows and any(rows[0][k] != row[k] for k in ("origin", "session")):
            raise ValueError("来源或会话不一致")
        rows.append(row)
    tail = rows.pop()
    if tail != dict(rows[-1], kind=16, a=0, b=0):
        raise ValueError("页尾不完整")
    session = rows[0]["session"]
    offset = block-session
    if offset == 0:
        if count < 2 or rows[0]["seq"] != 1 or rows[0]["kind"] != 1 or rows[0]["a"] or rows[0]["b"]:
            raise ValueError("首行异常")
        prior = rows[1]
        a, b = prior["a"], prior["b"]
        if (prior["kind"] != 14 or a >= session or b > 4 or
                (b == 0 and session != 1) or (0 < b < 4 and (not a or a+1 != session))):
            raise ValueError("开机核对异常")
    elif offset >= MAX_SESSION or not offset+2 <= rows[0]["seq"] <= 8*offset+1:
        raise ValueError("会话跨度或序号异常")
    for i, row in enumerate(rows):
        k, seq = row["kind"], row["seq"]
        # Camera 0.24.03 still writes the same BB header. Its screen and
        # touch notes may share a page with a film trial or a movie event.
        known = 1 <= k <= 15 or k == 17 or (k == 18 and _wall_event(row["a"], row["b"]))
        if (not known or (k == 8 and row["a"] == 3 and not 12 <= row["b"] <= 23)
                or (seq > 2 and k in (1, 14))
                or (i and not _ordered(rows[i-1], row))):
            raise ValueError("正文、序号或计时异常")
    return rows


def _session(origin: str, session: int, rows: list[dict]):
    issues, events, menu = [], [], []
    seen, conflicts = set(), set()
    if rows[0]["block"] != session:
        issues.append("缺会话首块")
    for i, row in enumerate(rows):
        seq = row["seq"]
        if seq in seen:
            conflicts.add(seq)
        seen.add(seq)
        if i and row["block"] != rows[i-1]["block"]:
            if row["block"] != rows[i-1]["block"]+1:
                issues.append("块号有缺口")
            if not _ordered(rows[i-1], row):
                issues.append("跨页序号、累计丢失或计时不连续")
    if conflicts:
        issues.append("序号冲突，已排除重号事件")
    lost = max(x["lost"] for x in rows)
    if lost:
        issues.append(f"累计丢弃 {lost}，类型未知")
    for row in rows:
        if row["seq"] in conflicts:
            continue
        k, a, b = row["kind"], row["a"], row["b"]
        if k == 5 and b >> 8 == 0x81f and a in (3, 4, 5, 6, 8) and (b & 255) <= 1:
            menu.append(dict(seq=row["seq"], stage=a, value=b & 1))
        if k != 17:
            continue
        decoded = decode_video(a, b)
        if decoded is None:
            issues.append("含未知或越界 VIDEO 值，已排除")
            continue
        events.append({**row, **decoded})
    actions = [ev["action"] for ev in events]
    issues = list(dict.fromkeys(issues))
    if actions:
        last = events[-1]
        summary = f"见 {len(events)} 条 VIDEO，末条 #{last['seq']} 17/{last['a']} {last['label']}"
        if last["action"] in ("reject", "selection", "settings", "s1", "s2", "screen"):
            summary += " · "+last["detail"]
        if last["action"] not in ("forward", "reject"):
            decision = next((e for e in reversed(events)
                             if e["action"] in ("forward", "reject")), None)
            if decision:
                summary += f"。同组最近判断 #{decision['seq']} {decision['label']} · {decision['detail']}"
    elif menu:
        summary = "有 OPEN GATE 菜单操作，未见有效 VIDEO"
    else:
        summary = "未见有效 VIDEO"
    if events and not set(actions).intersection(("forward", "reject", "return")):
        summary += "，未见录像入口判断或原调用返回"
    return dict(origin=origin, session=session, first_block=rows[0]["block"],
                last_block=rows[-1]["block"], rows=len(rows), lost=lost,
                half_screens=sum(x["kind"] == 9 and x["a"] == 1 and x["b"] == 0 for x in rows),
                view_returns=sum(x["kind"] == 9 and x["a"] == 3 and x["b"] == 0 for x in rows),
                menu=menu, video_count=len(events), rejected=actions.count("reject"),
                forwarded=actions.count("forward"), returned=actions.count("return"),
                summary=summary, partial=bool(issues), warnings=issues), events


def _empty(status, message):
    return dict(status=status, summary=message, warnings=[message] if status == "invalid" else [],
                partial=status == "invalid", sessions=[], events=[], valid_pages=0,
                bad_blocks=[], tool_version=VERSION)


def analyze_pages(pages: Mapping[str, bytes]) -> dict:
    """Basenames and original bytes, one batch. Never follows file paths."""
    blocks, bad, notices = {}, set(), []
    for name, raw in pages.items():
        match = FILENAME.fullmatch(name) if isinstance(name, str) else None
        if not match:
            continue
        block = int(match[1])
        if block in blocks:
            bad.add(block)
            notices.append("同号文件冲突，已排除冲突页")
        blocks[block] = raw
        if len(blocks) > MAX_BLOCK:
            return _empty("invalid", "BB 文件数量超限")
    if not blocks:
        return _empty("no_logs", "未取得 BB 日志，录像阶段未知")
    grouped = defaultdict(list)
    for block in sorted(blocks):
        if block in bad:
            continue
        try:
            rows = _page(block, blocks[block])
        except ValueError:
            bad.add(block)
            continue
        grouped[rows[0]["origin"], rows[0]["session"]].extend(rows)
    if bad:
        notices.append(f"{len(bad)} 页为空、损坏、冲突或不可读取，已跳过")
    if not grouped:
        result = _empty("invalid", "没有可用的完整 BB 页，录像阶段未知")
        result.update(bad_blocks=sorted(bad), warnings=list(dict.fromkeys(notices)))
        return result
    if min(blocks) != 1 or max(blocks) != len(blocks):
        notices.append("BB 文件编号不完整，仅按选入内容判读")
    if len({origin for origin, _ in grouped}) > 1:
        notices.append("同时含机身和模拟来源，已分开，勿合并判读")
    sessions, events = [], []
    for (origin, sid), rows in sorted(grouped.items()):
        info, batch = _session(origin, sid, rows)
        sessions.append(info)
        events.extend(batch)
        notices.extend(f"{origin} S{sid} {warn}" for warn in info["warnings"])
    summaries = []
    for origin, name in ORIGINS.items():
        source = [s for s in sessions if s["origin"] == origin]
        if not source:
            continue
        last = source[-1]
        line = f"{name}末组 S{last['session']} {last['summary']}"
        older = [s for s in source[:-1] if s["video_count"]]
        if older:
            line += f"。此前 S{older[-1]['session']} {older[-1]['summary']}"
        summaries.append(line)
    summary = "。".join(summaries)
    if notices:
        summary += "。整批存在缺口或异常"
    return dict(status="video" if events else "no_video", summary=summary+"。"+RECORDING,
                partial=bool(notices), warnings=list(dict.fromkeys(notices)),
                sessions=sessions, events=events, valid_pages=len(blocks)-len(bad),
                bad_blocks=sorted(bad), tool_version=VERSION)


def analyze(directory: Path) -> dict:
    """Read only bounded BB files in one local copy, no subdirectory traversal."""
    path = Path(directory)
    if os.name == "nt" and (path.drive.startswith("\\") or
            (path.drive and path.drive.lower() != Path(__file__).absolute().drive.lower())):
        return _empty("invalid", "请使用本机项目所在盘的日志副本")
    try:
        path = path.absolute()
        if any(p.is_symlink() or p.is_junction() for p in (*reversed(path.parents), path)) or path.resolve() != path:
            return _empty("invalid", "日志目录存在重定向，未读取")
        if not path.exists():
            return _empty("no_logs", "未取得本地 BB 日志目录，录像阶段未知")
        pages = {}
        for file in path.iterdir():
            if not FILENAME.fullmatch(file.name):
                continue
            if len(pages) >= MAX_BLOCK * 2:
                return _empty("invalid", "BB 文件数量超限")
            pages[file.name] = b""
            try:
                if file.is_symlink() or file.is_junction() or not file.is_file():
                    continue
                with file.open("rb") as stream:
                    pages[file.name] = stream.read(MAX_PAGE+1)
            except OSError:
                continue
        return analyze_pages(pages)
    except (OSError, RuntimeError, ValueError):
        return _empty("invalid", "无法安全读取本地 BB 日志目录")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="只读分析本地 GFXLOG 副本中的录像事件")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = parser.parse_args()
    result = analyze(args.directory)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(result["summary"])
        for warning in result["warnings"]:
            print("·", warning)
        for e in result["events"]:
            print(f"{e['origin']} S{e['session']} #{e['seq']} BB{e['block']:06d} "
                  f"17/{e['a']} {e['label']} · {e['detail']}")
    return 2 if result["status"] in ("no_logs", "invalid") else 0


if __name__ == "__main__":
    sys.exit(main())
