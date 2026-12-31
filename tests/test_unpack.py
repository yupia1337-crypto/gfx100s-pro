# SPDX-License-Identifier: GPL-2.0-only
"""Check one completed export against the owner's original DAT. Run from repo root."""
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "camera"))
from packer import dat_unpack as dat


def check(job):
    meta = json.loads((job / "manifest.json").read_text(encoding="utf-8"))
    original = (ROOT / "inputs" / dat.OFFICIAL_DAT_FILENAME).read_bytes()
    header = (job / "header.bin").read_bytes()
    payload = (job / "payload.bin").read_bytes()
    assert len(header) == meta["header_bytes"] == dat.OFFICIAL_DAT_OFFSET
    assert meta["input_bytes"] == len(original)
    assert dat.invert_bytes(header + payload) == original
    ram = (job / "ram.bin").read_bytes()
    assert len(ram) == meta["ram_bytes"] == dat.GFX100S_RAM_SIZE
    with (job / "regions.csv").open(encoding="utf-8-sig", newline="") as f:
        table = list(csv.DictReader(f))
    assert len(table) == len(meta["regions"]) == len(dat.GFX100S_213_REGIONS)
    for row, item, region in zip(table, meta["regions"], dat.GFX100S_213_REGIONS):
        name, start, offset, slot, encoding, limit = region
        assert row == {k: str(v) for k, v in item.items()}
        assert item["name"] == name and item["encoding"] == encoding
        assert item["ram_offset"] == start and item["dat_offset"] == offset
        assert item["payload_offset"] == offset - len(header)
        assert item["slot_bytes"] == slot and item["max_decoded_bytes"] == limit
        used = item["stored_bytes"]
        assert 0 < used <= slot
        block = payload[offset-len(header):offset-len(header)+used]
        expected = dat.decompress_method4(block) if encoding == "method4" else block
        size = len(expected)
        assert size == item["decoded_bytes"] <= limit
        assert (job / item["file"]).read_bytes() == expected == ram[start:start+size], name
    assert len({r["file"] for r in table}) == 10
    assert meta["bss"] == [dict(name=n, ram_offset=a, size=s)
                           for n, a, s in dat.GFX100S_213_BSS]
    print("PASS | DAT round trip, 10 regions, RAM slices, CSV, JSON and BSS map")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run with assertions enabled")
    base = ROOT / "output/unpack/2.13"
    job = Path(sys.argv[1]) if sys.argv[1:] else max(base.glob("run-*/manifest.json")).parent
    check(job)
