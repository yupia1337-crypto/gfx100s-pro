"""Read-only camera application replay, no device, stock image or host GUI."""
import argparse
import json
from pathlib import Path
import re
import struct
import sys

if not __debug__:
    raise RuntimeError("Assertions required")

PRO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRO))
from field25 import test_touch as touch, ui

WORK = PRO / "work/0.25.00"
OPEN, LIST, EVENT = touch.OPEN, touch.LIST, touch.EVENT
DIAG = touch.DIAG
SCREEN, ROOT, TP, TWICE = 0x01CC6424, 0x01555040, 0x018A404B, 0x018A4120
DRAG = 0xB011


def read(cpu, addr, size=4):
    return int.from_bytes(cpu.mem_read(addr, size), "little")


def fixture(job, t, image, packed, menu):
    u = touch.Panel(t, image, menu)
    at = packed.index(struct.pack("<4HII", 93, 0, 0x80d, 0, 8, 0))
    pool, extra = (u.syms[k] for k in ("g_menu_str_pool", "g_ui25_menu"))
    assert image.sym_sizes["g_ui25_menu"] == 3000
    assert image.sym_sizes["g_fold_space"] + 3000 == 4032
    assert image.sym_sizes["g_gfxp_tables"] == 5920
    assert image.sym_sizes["g_menu_str_pool"] == 8448
    for key in ("g_menu_str_pool", "g_ui25_menu", "g_menu_str_used", "g_child_tables",
                "g_child_entries", "g_child_props"):
        a = u.syms[key]
        start, length = at + a - u.table, image.sym_sizes[key]
        assert 0 <= start <= len(packed)-length
        u.cpu.mem_write(a, packed[start:start+length])
    count = read(u.cpu, u.syms["g_menu_str_used"])
    assert 0 < count <= 8448
    raw = bytes(u.cpu.mem_read(pool, count))
    diag = u.table + 1024
    assert read(u.cpu, diag+20) == extra and read(u.cpu, diag+24) == extra+136
    assert [read(u.cpu, extra+n*8) for n in range(17)] == [*range(16), 0x7ffffffe]
    assert u.cpu.mem_read(extra+136+16*48, 48) == b"\xff"*48
    for i, row in enumerate(ui.OPTIONS, 12):
        for k, label in enumerate(row, 1):
            addr = read(u.cpu, extra+136+i*48+k*4)
            assert pool <= addr < pool+count
            assert raw[addr-pool:].startswith(label.encode()+b"\0")
    labels = {k: pool+raw.index(b"\0"+k.encode()+b"\0")+1 for k in ui.ZH}
    labels["* ENGLISH"] = read(u.cpu, extra+136+12*48+8)
    group = u.syms["g_child_tables"]+4*32
    entries, props = read(u.cpu, group+20), read(u.cpu, group+24)
    assert read(u.cpu, group+4, 2) == 0x7d9
    for i in range(1, 40):
        pos, = [n for n in range(67) if read(u.cpu, entries+n*8) == i+12]
        addr = read(u.cpu, props+pos*48+8)
        assert pool <= addr < pool+count
        name = raw[addr-pool:].split(b"\0",1)[0].decode("ascii")
        assert name.startswith(f"Y{i:02} "), name
        labels[name] = addr
    return u, labels


def setting(u, item, event=touch.OK, other=False, opened=True):
    u.put(OPEN, int(opened))
    u.put(LIST, u.parent if other else u.table+1024, 4)
    u.put(LIST+8, item, 4)
    u.put(EVENT, event, 4)
    assert u.call("gfx_pro_hook_menu_commit", DIAG, item) == 1


def text_at(u, addr):
    dst = u.t.REQ+1024
    u.cpu.mem_write(dst, b"\xa5"*134)
    n = u.call("gfx_pro_hook_ascii_to_u16", addr, dst)
    assert 0 < n <= 64 and u.cpu.mem_read(dst+n*2, 4) == b"\0\0\xa5\xa5"
    return bytes(u.cpu.mem_read(dst,n*2)).decode("utf-16-le")


def languages(u, labels):
    mode = lambda: u.call("gfx_pro_native_menus_get_touch_menu")
    assert mode() == 0
    assert u.call("gfxp_touch_mode") == 0
    assert all(text_at(u, ptr) == name for name, ptr in labels.items())
    for row in (13, 15):
        setting(u, row, touch.DOWN)
        setting(u, row, touch.BACK)
        setting(u, row, other=True)
        setting(u, row, opened=False)
    setting(u, 16)
    assert mode() == 0 and text_at(u, labels["BLOOM"]) == "BLOOM"
    setting(u, 13)
    for name, ptr in labels.items():
        want = {"* ENGLISH": "- ENGLISH", "- ZH-CN": "* 简体中文"}.get(name, ui.ZH.get(name, name))
        got = text_at(u, ptr)
        assert got == want, (name, got, want)
        if name in ui.ZH:
            dst = u.t.REQ + 1024
            assert u.call("gfx_pro_hook_measure_text", ptr, dst) == 1
            w, h = struct.unpack("<HH", u.cpu.mem_read(dst,4))
            assert h == 48 and 0 < w <= 340
            if all(ord(c)>127 for c in want):
                assert w == len(want)*36
    # Non-project strings with exactly the same bytes follow the stock conversion.
    same = u.t.REQ + 1400
    u.cpu.mem_write(same, b"BLOOM\0")
    assert [ord(c) for c in text_at(u,same)] == [0xe100+ord(c) for c in "BLOOM"]
    setting(u, 15)
    assert mode() == 1 and u.call("gfxp_touch_mode") == 0
    assert text_at(u, labels["- MENU TOUCH ON"]) == "* 菜单触控开"
    u.put(TP, 0)
    assert mode() == 0 and u.call("gfx_pro_hook_tp_gate") == 0
    u.put(TP, 1)
    setting(u, 12)
    assert text_at(u, labels["TOUCH SHUTTER"]) == "TOUCH SHUTTER" and mode() == 1
    setting(u, 14)
    assert mode() == 0 and all(text_at(u, ptr) == name for name, ptr in labels.items())


def panel_work(u):
    """The .04 PREVIEW getter ran all 14 diagnostic reads on the I.Q. parent."""
    requests = []
    pc = u.syms["gfxp_diag_value"]
    u.cpu.hook_add(u.t.UC_HOOK_CODE, lambda *args: requests.append(1), begin=pc, end=pc)
    u.put(OPEN,1)
    u.put(LIST,u.parent,4)
    assert u.get(0x82d) == 2 and not requests
    assert u.get(DIAG) == 0 and len(requests) == 14


def contact(u, *, x=690, y=478, drag=False, grey=False, evf=False,
            closed=False, guard=False, outside=False, enable=True):
    """Start with an actual application contact callback, never seed the owner."""
    t = u.t
    u.put(t.TICK, 200, 4)
    u.put(t.LCD, (1280 | 960 << 16) if evf else (1024 | 768 << 16), 4)
    u.put(SCREEN, 0x400, 2)
    u.put(OPEN, 1)
    u.put(LIST, u.table+1024, 4)
    for offset, v in ((8,13), (12,13), (16,16), (20,8), (24,16)):
        u.put(LIST+offset, v, 4)
    u.put(LIST+32+13, int(grey))
    # Model only the I.Q. parent and root. The child comes from the actual candidate.
    u.put(u.parent, 93, 2)
    u.put(u.parent+16, ROOT, 4)
    u.put(u.parent+4, 0x12b if guard else 9, 2)
    u.put(TP, int(enable))
    u.put(t.TP_ID, 5, 4)
    u.put(t.TP_ID-6, x, 2)
    u.put(t.TP_ID-4, y, 2)
    u.put(TWICE, 300, 4)
    for phase in (1, 3):
        u.put(t.TP_ID-2, phase)
        assert u.call("gfx_pro_hook_tp_gate") == int(enable)
    if closed:
        u.put(OPEN, 0)
        u.put(SCREEN, 0x102, 2)
    if outside:
        u.put(LIST, u.table, 4)
    packet = (DRAG if drag else t.TAP, 0, 0, 5, x, y, x, y+80, *([0]*7))
    u.cpu.mem_write(t.EV, struct.pack("<15I", *packet))
    assert u.call("gfx_pro_tramp_touch_ui_recv") == 0
    key = read(u.cpu,t.EV)
    if key in (touch.OK, touch.BACK, touch.DOWN):
        assert u.call("gfx_pro_tramp_touch_ui_recv") == 0
        assert read(u.cpu,t.EV) == key | 0x800
    assert not u.trace()
    return key, read(u.cpu,TWICE)


def test_contacts(make):
    u = make()
    assert contact(u) == (u.t.TAP,300)
    u = make()
    setting(u, 15)
    assert contact(u, enable=False) == (u.t.TAP,300)
    for opts, key in (({},touch.OK), (dict(x=290),touch.BACK), (dict(drag=True),touch.DOWN),
                      (dict(evf=True),0), (dict(grey=True),0), (dict(guard=True),0),
                      (dict(closed=True),0), (dict(outside=True),0), (dict(x=5),0)):
        u = make()
        setting(u, 15)
        result, wait = contact(u,**opts)
        assert result == key, (opts,result,key)
        if key:
            assert wait == 0
    # A live view contact must keep the stock double-tap window and reach TEST.
    u = make()
    setting(u, 15)
    u.put(OPEN, 0)
    u.put(LIST, 0, 4)
    t = u.t
    u.put(t.TICK, 100, 4)
    u.put(t.TP_ID, u.finger+1, 4)
    u.put(TWICE, 300, 4)
    for phase in (1,3):
        u.put(t.TP_ID-2, phase)
        assert u.call("gfx_pro_hook_tp_gate") == 1
    assert read(u.cpu,TWICE) == 300
    u.match(1)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--job", required=True)
    name = parser.parse_args().job
    if not re.fullmatch(r"run-\d{8}-\d{6}-\d{6}",name):
        parser.error("expected run-YYYYMMDD-HHMMSS-ffffff")
    job = WORK/name
    assert job.resolve(strict=True) == job
    assert (job/"version.txt").read_text("ascii").strip() == "0.25.00"
    words = json.loads((job/"kit/manifest.json").read_text("utf8"))["words"]
    for site in ("tp_menu_gate","touch_ui_recv","ui_ascii_glyphs","ui_measure_text","ui_text_scale"):
        assert sum(row["name"] == site for row in words) == 1, site
    t = touch.prior.harness(job)
    menu = touch.check_menu(job)
    packed = (job/"card/FFBOOT.BIN").read_bytes()
    for slot in "ab":
        image = t.Elf32Image(job/f"kit/_build/gfx100s_pro_slot_{slot}.elf")
        def make():
            return fixture(job, t, image, packed, menu)
        languages(*make())
        panel_work(make()[0])
        test_contacts(lambda:make()[0])
        print(f"{slot} DIAG 16, EN/ZH {len(ui.ZH)}, Y01..39, OK/BACK, tap/drag, stock touch off, EVF, TEST, PREVIEW/DIAG 0/14")
    print("PASS UI /", name)


if __name__ == "__main__":
    main()
