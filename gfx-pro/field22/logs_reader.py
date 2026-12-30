"""GFX PRO 0.22.00 · 只读分析本机 GFXLOG 归档中的肩屏菜单和壁纸事件。

SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
_spec = spec_from_file_location("_field22_legacy", ROOT / "field19/logs_reader.py")
_legacy = module_from_spec(_spec)
_spec.loader.exec_module(_legacy)
_bb = _legacy._bb
_old_page = _bb._page
_old_decode = _legacy.decode_event

MENU = {3: "打开列表", 4: "预选", 5: "OK 确认请求", 6: "向右确认请求", 8: "RAM 存值"}
MODES = ("原厂", "正色", "反色")
PANEL = {
    1: ("读表结果", (None, "已发布", "缺文件", "长度错误", "格式或空图错误", "读卡错误", "忙")),
    2: ("应用选择", MODES),
    3: ("请求刷新", ("已请求", "被拒")),
    4: ("首次看见正常刷新", MODES + ("等壁纸",)),
    5: ("壁纸交给刷新函数后", ("返回零", "返回非零")),
}
NOTE = "存值可撤销，确认只表示请求。刷新函数返回值不判定成功或失败，屏幕效果需另行观察。"


def decode_event(kind, a, b, bank=None):
    """Decode a BB event. Keep raw values outside this description."""
    if kind == 5 and b >> 8 == 0x80F:
        value = b & 255
        if a not in MENU or value >= len(MODES):
            raise ValueError("肩屏菜单阶段或选项越界")
        action, label = MENU[a], MODES[value]
    elif kind == 18:
        if a not in PANEL:
            raise ValueError("未知肩屏事件")
        action, labels = PANEL[a]
        if not 0 <= b < len(labels) or labels[b] is None:
            raise ValueError("肩屏事件值越界")
        value, label = b, labels[b]
    else:
        return _old_decode(kind, a, b, _legacy.catalog() if bank is None else bank)
    return dict(topic="shoulder", action=action, value=value, label=label,
                short=label, name=label)


def _page(block, raw):
    """The field17 page envelope with kind 18 allowed only in the body."""
    if not isinstance(raw, bytes) or len(raw) > _bb.MAX_PAGE or b",18," not in raw:
        return _old_page(block, raw)
    if not 1 <= block <= _bb.MAX_BLOCK:
        raise ValueError("页号越界")
    lines = raw.decode("ascii").split("\r\n")
    count = len(lines) - 3
    if not 1 <= count <= 8 or lines[0] != _bb.HEADER or lines[-1]:
        raise ValueError("表头、行数或结尾异常")
    rows = []
    for line in lines[1:-1]:
        fields = line.split(",")
        if len(fields) != 11 or fields[0] != "0.09.00" or fields[1] not in _bb.ORIGINS:
            raise ValueError("版本、来源或列数异常")
        if not all(re.fullmatch(r"0|[1-9][0-9]{0,9}", f) for f in fields[2:]):
            raise ValueError("非规范数字")
        nums = list(map(int, fields[2:]))
        if max(nums) > _bb.U32:
            raise ValueError("字段溢出")
        row = dict(zip(_bb.FIELDS, fields[:2] + nums, strict=True))
        if row["block"] != block or row["count"] != count or not 1 <= row["session"] <= block:
            raise ValueError("页号或行数不符")
        if rows and any(rows[0][k] != row[k] for k in ("origin", "session")):
            raise ValueError("来源或会话不一致")
        rows.append(row)
    tail = rows.pop()
    if tail != dict(rows[-1], kind=16, a=0, b=0):
        raise ValueError("页尾不完整")
    session = rows[0]["session"]
    offset = block - session
    if not offset:
        first = rows[0]
        if count < 2 or first["seq"] != 1 or first["kind"] != 1 or first["a"] or first["b"]:
            raise ValueError("首行异常")
        prior = rows[1]
        a, b = prior["a"], prior["b"]
        if (prior["kind"] != 14 or a >= session or b > 4 or
                (b == 0 and session != 1) or (0 < b < 4 and (not a or a+1 != session))):
            raise ValueError("开机核对异常")
    elif offset >= _bb.MAX_SESSION or not offset+2 <= rows[0]["seq"] <= 8*offset+1:
        raise ValueError("会话跨度或序号异常")
    for i, row in enumerate(rows):
        k = row["kind"]
        if (not (1 <= k <= 15 or k in (17, 18)) or (row["seq"] > 2 and k in (1, 14))
                or (i and not _bb._ordered(rows[i-1], row))):
            raise ValueError("正文、序号或计时异常")
    return rows


# Only this private import chain uses the new envelope. GP, VIDEO, PREVIEW
# and the field19 archive path/size checks all read the same original bytes.
_bb._page = _page
_legacy.decode_event = decode_event


def _report(result):
    shoulder = [e for e in result["events"] if e.get("topic") == "shoulder"]
    result.update(shoulder=shoulder, shoulder_note=NOTE)
    return result


def analyze_pages(pages, bank=None):
    return _report(_legacy.analyze_pages(pages, bank))


def analyze(directory: Path):
    return _report(_legacy.analyze(directory))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="本机 GFXLOG 副本或其父目录")
    parser.add_argument("--json", action="store_true", help="含原 GP、LUT、预览和录像解析")
    args = parser.parse_args()
    try:
        report = analyze(args.directory)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    entries = report["shoulder"]
    for row in entries:
        print(row["origin"], f"S{row['session']} BB{row['block']:06} #{row['seq']}",
              f"{row['kind']}/{row['a']}/{row['b']}", row["action"], row["label"])
    for warning in report["warnings"]:
        print("注意", warning)
    panel = sum(row["kind"] == 18 for row in entries)
    print(f"肩屏菜单 {len(entries)-panel} 条，壁纸处理 {panel} 条。{NOTE}")


if __name__ == "__main__":
    main()
