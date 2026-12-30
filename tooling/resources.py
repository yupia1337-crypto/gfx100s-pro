# SPDX-License-Identifier: GPL-2.0-only
"""Public SD assets. All artwork is generated locally at 304 × 230."""
from pathlib import Path
from math import sin
import shutil

RES = Path(__file__).resolve().parents[1] / "resources"
SLOTS = ("Portra400", "KodakGold200", "Cinestill800T", "Vision3_500T", "FujiSuperia", "MyStyle")


def landscape(n):
    """MSB first, beginning with the bottom right pixel."""
    width, height = 304, 230
    buf = bytearray(width * height // 8)
    for x in range(width):
        ridge = int(111 + 20*sin(x/35+n) + 9*sin(x/16+n/2) + 3*sin(x/4))
        shore = int(161 + 13*sin(x/44-n) + 4*sin(x/12))
        cx = 56 + (n*43) % 192
        for y in range(height):
            disk = (x-cx)**2 + (y-66)**2 < (26+n%5)**2
            if y < ridge:
                ink = disk
            elif y < shore:
                ink = (x+y+n) % 4 < 2
            elif y < 182:
                ink = True
            else:
                ink = (y % 5 == 0 and abs(x-cx+12*sin(y*n)) < (235-y))
            if ink:
                bit = (height-1-y)*width + (width-1-x)
                buf[bit//8] |= 128 >> (bit%8)
    return b"GFXWALL1" + buf


def sky():
    """Public Y25 example, cool shadows and a selective blue-sky adjustment."""
    yield "# GFX PRO / public Y25 demo"
    yield "LUT_3D_SIZE 16"
    yield "DOMAIN_MIN 0 0 0"
    yield "DOMAIN_MAX 1 1 1"
    for b in range(16):
        for g in range(16):
            for r in range(16):
                blue = max(0, b-max(r,g))
                rgb = (r-.12*blue, g+.06*blue, b+.03*(15-b))
                yield " ".join(f"{min(1,max(0,v/15)):.4f}" for v in rgb)


def populate(card):
    (card / "GFXBOX").mkdir(parents=True)
    shutil.copytree(RES / "markers", card / "GFXLOG")
    looks = card / "LUTS"
    shutil.copytree(RES / "looks", looks)
    for i, name in enumerate(SLOTS, 1):
        shutil.copyfile(looks / (name + ".cube"), looks / f"LOOK{i:02}.CUB")
    (looks / "Y25.CUB").write_text("\n".join(sky()) + "\n", encoding="ascii", newline="\n")
    for n in range(1, 16):
        name = "GFXWALL.BIN" if n == 1 else f"GFXW{n:02}.BIN"
        (card / name).write_bytes(landscape(n))
