"""Read archived GFX PRO GP and BB pages locally, including 0.19.00 YUPIA.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def _load():
    spec = spec_from_file_location("_field19_history", ROOT/"field1801/observations.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_history = _load()
_bb = _history._video
_GP = re.compile(r"GP([0-9]{6})\.CSV", re.ASCII | re.I)
_GP_FIELDS = ("version,origin,sequence,dropped,tick10,folder,number,kind,route,lut,"
              "lut_source,film,touch,hdf,filename,write_lost")
_LEGACY = {0: "OFF", 1: "DISPLAY ONLY", 2: "STILLS + DISPLAY",
           4: "PORTRA 400", 5: "KODAK GOLD 200", 6: "CINESTILL 800T", 7: "VISION3 500T",
           8: "FUJI SUPERIA", 9: "MY STYLE", 10: "RA", 11: "FC", 12: "W+"}
_LUT = {1: "请求", 2: "读取成功", 3: "读取失败", 4: "RAM 发布", 5: "SD 发布"}
_MENU = {3: "进入", 4: "移动", 5: "OK", 6: "向右", 8: "设置"}


def catalog(path=HERE/"yupia.json"):
    raw = json.loads(path.read_text("utf8"))
    if not isinstance(raw, list) or len(raw) != 39:
        raise ValueError("需要 39 款个人滤镜")
    for i, entry in enumerate(raw, 1):
        code = f"Y{i:02}"
        if (entry["id"] != i or entry["short"] != code or entry["file"] != code+".CUB"
                or not entry["name"].strip() or not entry["label"].startswith(code + " ")):
            raise ValueError(f"目录映射异常 {code}")
    return {row["id"]+12: row for row in raw}


def _look(key, bank):
    if key in bank:
        entry = bank[key]
        return dict(key=key, short=entry["short"], name=entry["name"], label=entry["label"])
    if key not in _LEGACY:
        raise ValueError("未知 CUSTOM 编号")
    return dict(key=key, short=_LEGACY[key], name=_LEGACY[key], label=_LEGACY[key])


def decode_event(kind, a, b, bank):
    """Return one LUT observation. Unrelated events stay in their own decoder."""
    if kind == 7:
        if a not in _LUT or (a == 4 and not 4 <= b <= 8) or not 1 <= b <= 52:
            raise ValueError("非法读表阶段或编号")
        if b == 35:
            return dict(action=_LUT[a], key=None, name="USER.CUBE",
                        label="USER.CUBE", short="USER.CUBE")
        key = 35 if b == 52 else b
        return dict(action=_LUT[a], **_look(key, bank))
    if kind == 6 and a == 2:
        return dict(action="当前 CUSTOM", **_look(b, bank))
    if kind == 5 and b >> 8 == 0x7D9:
        key = b & 255
        if a not in _MENU or key in (10, 11, 12):
            raise ValueError("非法 CUSTOM 菜单事件")
        if a != 8 and 0x91 <= key <= 0x93:
            key = 10 + key-0x91
        return dict(action=_MENU[a], **_look(key, bank))
    return None


def _uint(field):
    if not re.fullmatch(r"0|[1-9][0-9]{0,9}", field) or int(field) > 0xffffffff:
        raise ValueError("整数格式或范围错误")
    return int(field)


def gp_rows(raw, bank):
    """Validate the full GP page before exposing any references from it."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1024:
        raise ValueError("GP 页长度异常")
    lines = raw.decode("ascii").split("\r\n")
    if not 3 <= len(lines) <= 10 or lines[0] != _GP_FIELDS or lines[-1]:
        raise ValueError("GP 表头、行数或结尾异常")
    result = []
    for line in lines[1:-1]:
        row = dict(zip(_GP_FIELDS.split(","), line.split(","), strict=True))
        for k in ("sequence", "dropped", "tick10", "write_lost"):
            row[k] = _uint(row[k])
        for k in ("folder", "number", "lut", "film", "touch", "hdf"):
            row[k] = _uint(row[k]) if row[k] else None
        if (row["version"] != "0.08.00" or row["origin"] not in ("CAMERA", "SIM")
                or not row["sequence"] or row["kind"] not in ("JPG", "RAF")
                or row["route"] not in ("", "A", "B", "AB", "RAF_A_JPG_B")
                or row["film"] not in (None, 0, 32, 33, 34, 35, 36, 37)
                or row["touch"] not in (None, 0, 1, 2) or row["hdf"] not in (None, 0, 1, 2, 3)
                or (row["folder"] is not None and not 100 <= row["folder"] <= 999)
                or (row["number"] is not None and not 1 <= row["number"] <= 9999)):
            raise ValueError("GP 字段无效")
        if result and (row["origin"] != result[-1]["origin"] or
                       row["sequence"] <= result[-1]["sequence"]):
            raise ValueError("GP 页内来源或序号冲突")
        if row["filename"]:
            if not row["number"] or row["filename"] not in (
                    f"{prefix}{row['number']:04}.{row['kind']}" for prefix in ("DSCF", "_DSF")):
                raise ValueError("GP 照片号与文件名冲突")
        key, source = row["lut"], row["lut_source"]
        if (source not in ("", "RAM", "SD", "OFF") or (source == "OFF" and key != 0)
                or (source == "RAM" and key not in range(4, 9))
                or (source == "SD" and not key) or (key and key >= 10 and row["film"])):
            raise ValueError("GP 来源或胶片状态冲突")
        row["look"] = None if key is None else _look(key, bank)
        result.append(row)
    return result


def analyze_pages(pages, bank=None):
    bank = catalog() if bank is None else bank
    video = _bb.analyze_pages(pages)
    warnings = list(video["warnings"])
    events, captures, gp = [], [], {}
    for name, raw in pages.items():
        if not isinstance(name, str):
            continue
        match = _GP.fullmatch(name)
        if match:
            number = int(match[1])
            if not 1 <= number <= 8192 or number in gp:
                warnings.append(f"{name} 号段非法或重号")
                gp[number] = []
                continue
            try:
                gp[number] = [dict(row, page=name) for row in gp_rows(raw, bank)]
            except ValueError as error:
                warnings.append(f"{name} 已排除，{error}")
            continue
        match = _bb.FILENAME.fullmatch(name)
        if not match or int(match[1]) in video["bad_blocks"] or not video["sessions"]:
            continue
        for row in _bb._page(int(match[1]), raw):
            try:
                decoded = decode_event(row["kind"], row["a"], row["b"], bank)
            except ValueError as error:
                warnings.append(f"{name} #{row['seq']} 已排除，{error}")
                continue
            if decoded:
                events.append(dict(row, **decoded))
    for number in sorted(gp):
        captures.extend(gp[number])
    if any(c["dropped"] or c["write_lost"] for c in captures):
        warnings.append("GP 存在丢弃或未确认写入")
    events.sort(key=lambda row: (row["origin"], row["session"], row["block"], row["seq"]))
    return dict(captures=captures, events=events, warnings=warnings, partial=bool(warnings),
                observations=_history._decode_pages(pages) if video["sessions"] else [])


def analyze(directory: Path):
    directory = Path(directory)
    if ".." in directory.parts or directory.drive.lower() not in ("", ROOT.drive.lower()):
        raise ValueError("只接受项目所在本机盘的归档")
    directory = directory.absolute()
    if directory.drive.lower() != ROOT.drive.lower() or any(
            p.is_symlink() or p.is_junction() for p in (*reversed(directory.parents), directory)):
        raise ValueError("请指定本机目录")
    if directory.name.upper() != "GFXLOG":
        directory /= "GFXLOG"
    if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
        raise ValueError("找不到本机 GFXLOG 归档")
    pages = {}
    for file in directory.iterdir():
        if not (_GP.fullmatch(file.name) or _bb.FILENAME.fullmatch(file.name)):
            continue
        if len(pages) >= 8192+_bb.MAX_BLOCK:
            raise ValueError("归档数量超限")
        pages[file.name] = b""
        try:
            if file.is_symlink() or file.is_junction() or not file.is_file():
                continue
            with file.open("rb") as stream:
                pages[file.name] = stream.read(1025)
        except OSError:
            continue
    return analyze_pages(pages)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = analyze(args.directory)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for row in report["events"]:
            print(row["origin"], f"S{row['session']} #{row['seq']}", row["action"],
                  row["short"], row["name"] if row["short"] != row["name"] else "")
        for row in report["captures"]:
            item = row["look"]
            print(row["origin"], row["page"], row["filename"] or "编号未知", row["route"] or "?",
                  item["short"] if item else "未知", item["name"] if item else "",
                  row["lut_source"] or "来源未知")
        for warning in report["warnings"]:
            print("注意", warning)
        print(f"GP {len(report['captures'])} 条，菜单和 LUT 事件 {len(report['events'])} 条。"
              "记录的是保存或调用时的状态，画面需另行核实。")
