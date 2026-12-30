# SPDX-License-Identifier: GPL-2.0-only
"""Packed-image reader shared with the GFX PRO local Cinema build."""
import struct

NAMES = {"FFINIT.BIN": 41568}

def require(ok, why):
    if not ok:
        raise ValueError(why)


def unpack(data, stage):
    """Reconstruct the emitted image using only its described copy/clear records."""
    offset, size = stage["address"], stage["size"]
    length = (stage["raw_bytes"] + 4095) & ~4095
    require(len(data) == stage["packed_bytes"] <= length <= 128 * 1024**2, "image size")
    require(0x1000 <= offset and 0 < size <= 8192 and offset+size <= 0x40000, "stage range")
    require(struct.unpack_from("<I", data, 32)[0] == offset, "entry")
    desc = memoryview(data)[offset:offset+size]
    _, n, start, dest, vector, saved, copies, zeros = struct.unpack_from("<8I", desc, stage["header"])
    require((n,start,vector,saved) == (size,offset,32,dest), "stage header")
    pos = stage["records"]
    require(pos >= stage["header"]+32 and pos+12*copies+8*zeros <= size, "record extent")
    image = bytearray(length)
    image[:len(data)] = data
    limit = length
    for _ in range(copies):
        dst, src, k = struct.unpack_from("<3I", desc, pos)
        require(k > 0 and 0x40000 <= src < src+k <= min(len(data),dst) and dst+k <= limit, "copy")
        image[dst:dst+k] = image[src:src+k]
        limit, pos = dst, pos+12
    for _ in range(zeros):
        dst, k = struct.unpack_from("<2I", desc, pos)
        require(0x40000 <= dst < dst+k <= length, "zero")
        image[dst:dst+k] = bytes(k)
        pos += 8
    struct.pack_into("<I", image, vector, saved)
    image[offset:offset+size] = bytes(size)
    return image[:stage["raw_bytes"]], copies, zeros
