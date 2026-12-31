# SPDX-License-Identifier: GPL-2.0-only
"""Export the stock GFX100S 2.13 image and its regions with the build decoder."""
import csv
from datetime import datetime
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "camera"))
from packer import dat_unpack as dat

# Stable filename and bilingual description keyed by the decoder's region name.
REGIONS = {
    "loader+sync": ("loader-sync", "Loader and synchronization data", "加载与同步数据"),
    "section table": ("section-table", "Section directory", "分区目录"),
    "kernel0": ("kernel0", "Kernel segment", "内核段"),
    "resources1": ("resources1", "First resource bank", "第一组资源"),
    "resources2": ("resources2", "Second resource bank", "第二组资源"),
    "module3": ("module3", "Module 3", "模块 3"),
    "module4": ("module4", "Module 4", "模块 4"),
    "section5": ("section5", "Decoded section 5", "展开后的第 5 段"),
    "section6": ("section6", "Decoded section 6", "展开后的第 6 段"),
    "overlays": ("overlays", "Overlay bank", "覆盖段集合"),
}


def export(source, parent):
    container, ram, info = dat.load_ram_from_dat(source)
    job = parent / datetime.now().strftime("run-%Y%m%d-%H%M%S-%f")
    (job / "regions").mkdir(parents=True)
    data = memoryview(container)
    image = memoryview(ram)
    (job / "header.bin").write_bytes(data[:info.dat_offset])
    (job / "payload.bin").write_bytes(data[info.dat_offset:])
    (job / "ram.bin").write_bytes(image)
    rows = []
    for name, address, offset, capacity, encoding, limit in dat.GFX100S_213_REGIONS:
        stem, en, zh = REGIONS[name]
        size, used = (struct.unpack_from("<II", data, offset)
                      if encoding == "method4" else (capacity, capacity))
        file = f"regions/{stem}.bin"
        (job / file).write_bytes(image[address:address + size])
        rows.append(dict(file=file, name=name, encoding=encoding, ram_offset=address,
                         dat_offset=offset, payload_offset=offset-info.dat_offset,
                         stored_bytes=used, slot_bytes=capacity, decoded_bytes=size,
                         max_decoded_bytes=limit, english=en, chinese=zh))
        print(f"  {file:<27} {size:>10,} B  {zh}")
    bss = [dict(name=name, ram_offset=start, size=size)
           for name, start, size in dat.GFX100S_213_BSS]
    meta = dict(model="GFX100S", firmware="2.13", input=info.filename,
                input_bytes=info.size, header_bytes=info.dat_offset, ram_bytes=len(ram),
                regions=rows, bss=bss)
    with (job / "regions.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (job / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2)
                                       + "\n", encoding="utf-8")
    return job


if __name__ == "__main__":
    print("GFX100S 2.13 | Unpacking stock firmware / 正在解包原厂固件")
    try:
        path = export(ROOT / "inputs" / dat.OFFICIAL_DAT_FILENAME,
                      ROOT / "output" / "unpack" / "2.13")
    except ValueError:
        sys.exit("Check inputs/GXUP0004.DAT for GFX100S 2.13 / 请核对机型和固件版本")
    print("Unpacked / 解包完成", path)
    print("Open regions.csv / 打开 regions.csv 查看分区表")
