# SPDX-License-Identifier: GPL-2.0-only
# ELF reader extracted from xlxsui R34, scripts/compile.py.
import struct

def elf_image(path):
    """方法说明：读取ARM ELF的PT_LOAD段和符号表，供两个独立组件共用。"""
    raw = path.read_bytes()
    header = struct.unpack_from('<16sHHIIIIIHHHHHH', raw)
    segments = [struct.unpack_from('<8I', raw, header[5] + index * header[9]) for index in range(header[10])]
    sections = [struct.unpack_from('<10I', raw, header[6] + index * header[11]) for index in range(header[12])]
    symbols = {}
    for section in sections:
        if section[1] != 2:
            continue
        strings = sections[section[6]]
        names = raw[strings[4]:strings[4] + strings[5]]
        for at in range(section[4], section[4] + section[5], section[9]):
            name, value, *_ = struct.unpack_from('<IIIBBH', raw, at)
            symbols[names[name:names.index(0, name)].decode()] = value
    return raw, [segment for segment in segments if segment[0] == 1 and segment[5]], symbols
