# SPDX-License-Identifier: GPL-2.0-only
"""Save a desktop preview of the primary wallpaper from each completed build."""
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 304, 230


def preview(src):
    pixels = src.read_bytes()[8:]
    # The panel starts at the bottom right. A BMP starts at the bottom left.
    rows = bytearray()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            bit = y * WIDTH + WIDTH - 1 - x
            black = pixels[bit // 8] & (128 >> (bit % 8))
            rows.extend(b"\x00" * 3 if black else b"\xff" * 3)
    header = struct.pack("<2sIHHI", b"BM", 54 + len(rows), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, WIDTH, HEIGHT, 1, 24, 0, len(rows), 0, 0, 0, 0)
    target = src.parents[1] / "wallpaper.bmp"
    target.write_bytes(header + info + rows)
    print(target)


if __name__ == "__main__":
    for receipt in sorted((ROOT / "output").glob("*/run-*/integration.json")):
        preview(receipt.parent / "card/GFXWALL.BIN")
