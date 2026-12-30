"""0.25.00. Exercise the application UI queue and the packed touch/DIAG rows."""
from pathlib import Path
import struct
import sys

if not __debug__:
    raise RuntimeError("Assertions required")

PRO = Path(__file__).resolve().parents[1]
WORK = PRO / "work/0.25.00"
sys.path.insert(0, str(PRO))
from field2403 import test_touch as prior


# Existing application menu and contact fixture fields.
OPEN, LIST, EVENT = 0x01B08A24, 0x01B07E7C, 0x01CB6B70
OK, BACK, DOWN, UP = 1, 9, 62, 58
REL = 0x800
TOUCH, DIAG = 0x80D, 0x82C


def check_menu(job):
    packed = (job / "card/FFBOOT.BIN").read_bytes()
    tag = b"DIAG 0.25.00\0"
    title = packed.index(tag) + len(tag)
    table = packed.index(struct.pack("<4HII", 93, 0, TOUCH, 0, 8, 0))
    rows = packed[table:table+5920]
    off, = struct.unpack_from("<H", rows, 5918)
    assert 722 <= off < title and off + 207 <= 8448
    strings = packed[title-off:title+207]
    assert b"TEST\0TEST / NO SHOT\0SHOT\0AF-S + ONE SHOT\0TOUCH SHUTTER\0" in strings
    assert strings[off+144:off+168] == b"T--H-V-\0T--H-V- N-- G--\0"
    assert struct.unpack_from("<8I", rows, 32) == (0, 0, 1, 0, 2, 0, 0x7ffffffe, 0)
    assert struct.unpack_from("<4HII", rows, 1024) == (93, 0, DIAG, 0, 8, 0)
    print("Packed TOUCH SHUTTER, TEST / NO SHOT, AF-S + ONE SHOT and DIAG row 7")
    return rows, strings, off


class Panel(prior.UI):
    """Use the packed menu tables that are empty in the unpopulated ELF."""

    def __init__(self, t, image, menu):
        super().__init__(t, image)
        rows, strings, off = menu
        self.table = self.syms["g_gfxp_tables"]
        pool = self.syms["g_menu_str_pool"]
        self.line = pool + off + 144
        self.parent, choices = struct.unpack_from("<II", rows, 16)
        assert choices == self.table + 32 and len(strings) <= self.table - pool
        self.cpu.mem_write(self.table, rows)
        self.cpu.mem_write(pool, strings)
        self.put(self.syms["g_menu_str_used"], len(strings), 4)

    def get(self, group):
        dest = self.t.REQ + 64
        self.put(dest, 0xffffffff, 4)
        assert self.call("gfx_pro_hook_menu_get", group, dest) == 1
        return int.from_bytes(self.cpu.mem_read(dest, 4), "little")

    def keypad(self, key):
        raw = self.call("gfxp_touch_status") & 255
        visible = self.call("gfxp_diag_value", 10)
        self.send(key, 0, raw, visible)
        self.put(EVENT, key, 4)
        self.send(key | REL, 0, raw, visible)

    def choose(self, mode, *, back=False):
        self.put(OPEN, 1)
        self.put(LIST, self.parent, 4)
        old = self.get(TOUCH)
        self.keypad(OK)
        self.put(LIST, self.table, 4)
        super().choose(old)  # the initial store on opening a list
        step = 1 if old < mode else -1
        for value in range(old + step, mode + step, step):
            self.keypad(DOWN if step > 0 else UP)
            super().choose(value)
        self.keypad(BACK if back else OK)
        if not back:
            super().choose(mode)
        self.put(LIST, self.parent, 4)
        assert self.get(TOUCH) == (old if back else mode)
        self.put(OPEN, 0)
        self.put(LIST, 0, 4)
        assert self.call("gfxp_touch_mode") == (old if back else mode)

    def panel(self, code):
        # Read both actual labels after the parent query and after opening DIAG.
        self.put(OPEN, 1)
        expected = b"T--" if code is None else f"T{code:02}".encode("ascii")
        for address in (self.parent, self.table + 1024):
            self.put(LIST, address, 4)
            assert self.get(DIAG) == 0
            for i in (0, 8):
                actual = bytes(self.cpu.mem_read(self.line + i, 3))
                assert actual == expected, (actual, expected)
        self.put(OPEN, 0)
        self.put(LIST, 0, 4)


def menu_path(t, image, menu):
    ui = Panel(t, image, menu)
    ui.panel(None)
    ui.choose(2, back=True)
    ui.panel(None)
    ui.choose(1)
    ui.diag(0, 25)
    ui.panel(25)
    ui.choose(2, back=True)
    ui.panel(25)
    ui.choose(2)
    ui.diag(0, 26)
    ui.panel(26)
    ui.choose(0)
    ui.panel(None)
    assert not ui.trace()

    ui = Panel(t, image, menu)
    ui.choose(1)
    # The same contact ID reaches the touch task, press/lift and TAP.
    # No menu action or mode store between the contact and its delayed TAP.
    ui.finger = 1
    ui.put(t.TP_ID, ui.finger, 4)
    for phase in (1, 3):
        ui.put(t.TP_ID - 2, phase)
        assert ui.call("gfx_pro_hook_tp_gate") == 1
        ui.send(0xB00D if phase == 1 else 0xB00C, 0, 0, 24)
    assert not ui.trace()
    ui.finger -= 1  # UI.send increments the ID for a TAP
    ui.send(t.TAP, 0, 1, dt=30, box=0)
    ui.send(t.DRAW, 1, 2, box=4)
    ui.send(t.DRAW, 2, 11)
    assert ui.trace() == [(8, 2, 1), (8, 2, 2), (8, 2, 11)]
    ui.panel(11)
    ui.match(2, late=True)
    ui.panel(10)
    assert ui.trace().count((9, 4, 0)) == 1

    ui = Panel(t, image, menu)
    ui.choose(1)
    ui.send(0xB00D, 0, 0, 24)
    ui.send(0xB00C, 0, 0, 24)
    ui.panel(24)
    assert not ui.trace()
    ui.send(t.TAP, 1, 6, box=0)  # searching before delivery is not a fresh AF
    ui.send(t.DRAW, 2, 6, box=4)
    ui.send(t.TAP, 0, 1, box=0, dt=60)
    ui.send(0xB00C, 1, 4, 22, box=4)  # an event after TAP cancels the trial
    ui.send(t.DRAW, 2, 4, 22)
    ui.panel(22)
    assert ui.trace() == [(8, 2, 6), (8, 2, 1), (8, 2, 4), (8, 3, 22)]


def media(t, image, menu):
    for switches in ((14,), (15,), (14, 15)):
        ui = Panel(t, image, menu)
        for event in switches:
            ui.send(event, 0, 0)  # before the user even enables touch AF
        ui.match(1)
        ui.panel(11)
        assert (9, 4, 0) not in ui.trace()
        ui.match(2)
        ui.panel(10)
        assert ui.trace().count((9, 4, 0)) == 1
    for edge in (14, 15, 14 | REL, 15 | REL):
        for ready in (False, True):
            ui = prior.UI(t, image)
            ui.choose(2)
            ui.send(t.TAP, 0, 1, box=0)
            ui.send(t.DRAW, 1, 2, box=4)
            if ready:
                ui.send(t.DRAW, 2, 9)
            ui.send(edge, 2 if ready else 1, 4, 22)
            ui.send(t.DRAW, 2, 4, 22)
            assert ui.trace()[-2:] == [(8, 2, 4), (8, 3, 22)]
            assert (9, 4, 0) not in ui.trace()


def competing_keys(t, image):
    for key, sub in ((7, 0), (8, 0), (13, 0), (16, 0), (0x40E, 0),
                     (0x40F, 0), (14, 1), (15, 1)):
        ui = prior.UI(t, image)
        for edge in (key, key | REL):
            packet = struct.pack("<15I", edge, sub, *([0] * 13))
            ui.cpu.mem_write(t.EV, packet)
            assert ui.call("gfx_pro_tramp_touch_ui_recv") == 0
            assert ui.cpu.mem_read(t.EV, 60) == packet
            if edge == key:
                ui.send(14, 0, 0)
                ui.send(15, 0, 0)
                ui.choose(2)
                ui.send(t.TAP, 0, 8, 12, dt=1200, box=0)
                ui.send(t.DRAW, 2, 8, 12, box=4)
                assert ui.trace() == [(8, 2, 8), (8, 3, 12)]
        ui.match(1)
        assert (9, 4, 0) not in ui.trace()


def menu_contact(t, image, menu):
    for mode, end in ((1, 11), (2, 10)):
        ui = Panel(t, image, menu)
        ui.match(mode)
        trace = ui.trace()
        ui.put(OPEN, 1)
        ui.send(t.TAP, 0, end, dt=60, box=0)
        ui.send(0xB00C, 0, end)
        ui.panel(end)
        assert ui.trace() == trace
        ui.finger -= 1  # replay the same menu contact after the quiet interval
        ui.send(t.TAP, 0, 7, dt=60)
        ui.send(t.TAP, 0, 7, dt=1)
        ui.send(t.DRAW, 2, 7, box=4)
        assert ui.trace() == trace + [(8, 2, 7)] * 2
    ui = prior.UI(t, image)
    ui.choose(2)
    ui.send(t.TAP, 0, 1)
    ui.send(t.DRAW, 1, 2, box=4)
    ui.put(OPEN, 1)
    ui.send(t.DRAW, 2, 4, 13)
    assert ui.trace()[-2:] == [(8, 2, 4), (8, 3, 13)]
    assert (9, 4, 0) not in ui.trace()


def main(arg):
    job = ((WORK / arg) if arg.startswith("run-") else Path(arg)).resolve(strict=True)
    assert job.parent == WORK and job.name.startswith("run-")
    menu = check_menu(job)
    t = prior.harness(job)
    for slot in "ab":
        image = t.Elf32Image(job / f"kit/_build/gfx100s_pro_slot_{slot}.elf")
        for suite in (prior.original, prior.late_box, prior.rejected, prior.unsafe_sequences):
            suite(t, image)
        menu_path(t, image, menu)
        media(t, image, menu)
        competing_keys(t, image)
        menu_contact(t, image, menu)
        print(f"{slot}: prior touch guards and BB queue, packed OK/BACK and DIAG T24/25/26,"
              " media before enable and during SEARCH/READY, menu TAP, key qualifiers,"
              " TEST T11 without S2 and SHOT T10 with exactly one S2 down/up")
    print("PASS TOUCH /", job.name)


if __name__ == "__main__":
    main(sys.argv[1])
