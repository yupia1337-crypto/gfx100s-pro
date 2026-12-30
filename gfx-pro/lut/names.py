"""GFX PRO six fixed files. Only validated camera text reaches generated C.
SPDX-License-Identifier: GPL-2.0-only
"""
import json
from pathlib import Path
import re

SCHEMA = "0.04.00"
FILES = ("Portra400.cube", "KodakGold200.cube", "Cinestill800T.cube",
         "Vision3_500T.cube", "FujiSuperia.cube", "MyStyle.cube")
LONG = ("PORTRA 400", "GOLD 200", "CINESTILL 800T", "VISION3 500T", "FUJI SUPERIA", "MY STYLE")
OLD = ("PORTRA", "GOLD", "CINE", "VISION3", "SUPERIA", "MY LUT")
SHORT = ("POR", "GOLD", "CINE", "V3", "FUJI", "MY")
RAM = ("RAM P", "RAM G", "RAM C", "RAM V", "RAM F")
# Only the subset in 0.03.00's existing font_widths.generated.h used in names.
WIDTH = dict(zip(" ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
                 (14,26,23,25,26,22,21,26,25,14,20,23,21,31,25,28,23,28,23,23,23,25,25,35,25,25,20,
                  *([23]*10)), strict=True))
RESERVED = ("OFF", "ON", "NONE", "STOP", "DISP", "BOTH", "NAT", "NATURAL COLOR",
            "FILE LV", "FILE ALL", "DISPLAY ONLY", "STILLS DISPLAY", "NO CARD", "NO FILE",
            "BAD SIZE", "BAD FILE", "CUT OFF", "IO ERROR", "BUSY", "LOADING", "LOG ON",
            "LOOK", "3D OFF", "LV 3D", "JPG 3D", "CUSTOM 3D LUT", "SD", "ERROR")


def defaults():
    return {"version": SCHEMA, "slots": [
        {"file": f, "long": label, "short": code}
        for f, label, code in zip(FILES, LONG, SHORT, strict=True)]}


def unique(fields):
    obj = {}
    for key, val in fields:
        if key in obj:
            raise ValueError("清单包含重复字段")
        obj[key] = val
    return obj


def parse(text):
    if len(text) > 4096:
        raise ValueError("六槽清单过大")
    return validate(json.loads(text, object_pairs_hook=unique))


def width(value):
    return sum(WIDTH[c] for c in value)


def key(value):
    return value.replace(" ", "")


def validate(data):
    if (type(data) is not dict or set(data) != {"version", "slots"}
            or data["version"] != SCHEMA or type(data["slots"]) is not list
            or len(data["slots"]) != 6):
        raise ValueError("需要有效的 0.04.00 六槽清单")
    owners = {key(label): 0 for label in RESERVED}
    for i,(item, file) in enumerate(zip(data["slots"], FILES, strict=True), 1):
        if (type(item) is not dict or set(item) != {"file","long","short"} or item["file"] != file):
            raise ValueError(f"第 {i} 槽文件名或字段不符，必须为 {file}")
        for field,title,limit in (("short","短码",120), ("long","长名",340)):
            text = item[field]
            where = f"第 {i} 槽{title}"
            if (type(text) is not str or len(text)>32
                    or not re.fullmatch("[A-Z0-9]+(?: [A-Z0-9]+)*", text)):
                raise ValueError(where+"只接受大写 A–Z、0–9 和词间单个空格")
            if width(text) > limit:
                raise ValueError(f"{where}过宽（{width(text)} / {limit}），请缩短")
            identity = key(text)
            if identity.startswith("RAM") or owners.get(identity) == 0:
                raise ValueError(where+"与机身状态冲突")
            if owners.setdefault(identity, i) != i:
                raise ValueError(f"{where}与第 {owners[identity]} 槽重名")
    return data


def ram_labels(data):
    return [(RAM[i], RAM[i]) if item == ref else (f"RAM {i+1}", "RAM " + item["short"])
            for i,(item,ref) in enumerate(zip(data["slots"][:5], defaults()["slots"][:5], strict=True))]


def apply(root, data):
    """Called once by the builder, after all ordinary overlays, in a clean copy."""
    validate(data)
    root = Path(root).absolute()
    base = Path(__file__).resolve().parents[2]/"camera-lut"/"upstream"
    header, menu = [root/"payload"/"src"/name for name in ("pro_named_lut.h","pro_native_menus.c")]
    for path in (menu, header):
        if (path.resolve(strict=True) != path or path.resolve().is_relative_to(base.resolve())
                or not path.is_file() or path.stat().st_nlink != 1):
            raise ValueError("仅允许修改独立源码副本")
    original = header.read_text("utf8")
    pattern = r'    X\("([^"]+)",\s*"([^"]+)",\s*"([^"]+)"\)'
    if re.findall(pattern, original) != list(zip(OLD,LONG,FILES)):
        raise ValueError("六槽源表已变化")
    rows = iter(data["slots"])
    new = re.sub(pattern, lambda _: '    X("{short}", "{long}", "{file}")'.format(**next(rows)), original)
    text = menu.read_text("utf8")
    for i, (short, label) in enumerate(ram_labels(data)):
        prefix = '    { PRO_MENU_CUSTOM_3D_LUT, 0x%Xu, 0xFFu, 0u, ' % (0x89+i)
        old = prefix + f'"{RAM[i]}", "{RAM[i]}" }},'
        if text.count(old) != 1:
            raise ValueError("需要先应用 LUT 覆盖")
        text = text.replace(old, prefix + f'"{short}", "{label}" }},')
    header.write_text(new, encoding="utf8", newline="\n")
    menu.write_text(text, encoding="utf8", newline="\n")

