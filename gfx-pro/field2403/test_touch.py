"""Read-only GFX PRO 0.24.03 application-ELF touch and BB queue replay."""
from importlib import util
from pathlib import Path
import struct
import sys

if not __debug__:
    raise RuntimeError("Assertions required")

PRO = Path(__file__).resolve().parents[1]
WORK = PRO / "work/0.24.03"


def check_menu(job):
    packed = (job / "card/FFBOOT.BIN").read_bytes()
    assert b"TEST\0TEST / NO SHOT\0SHOT\0AF-S + ONE SHOT\0TOUCH SHUTTER\0" in packed
    panel = b"DIAG 0.24.03\0"
    row = packed.index(panel) + len(panel) + 6 * 24
    assert packed[row:row+24] == b"T--H-V-\0T--H-V- N-- G--\0"
    print("Packed menu: TEST / NO SHOT, AF-S + ONE SHOT, DIAG row 7 T--")


def harness(job):
    # Use the original queue fixture and the selected job's ELF reader.
    # Import by file, since the new overlay itself is named touch.py.
    sys.path[:0] = [str(PRO.parent / "firmware/tools/python"), str(job / "src"), str(PRO)]
    spec = util.spec_from_file_location("touch_fixture", PRO / "touch/replay.py")
    t = util.module_from_spec(spec)
    spec.loader.exec_module(t)
    return t


class UI:
    def __init__(self, t, image):
        self.t, self.syms = t, image.syms
        cpu = self.cpu = t.Uc(t.UC_ARCH_ARM, t.UC_MODE_ARM)
        cpu.mem_map(0, 0x8000000)
        cpu.mem_map(t.LCD & ~4095, 4096)
        for start, end, offset in image._alloc:
            cpu.mem_write(start, image.raw[offset:offset + end - start])
        self.tick, self.finger = 100, 0
        self.calls, self.timeouts = [], []
        self.free, self.held = 1, 0
        for pc in (t.RECV, t.WAIT, t.HELD, t.QUIET, *t.MENU_STUBS):
            cpu.hook_add(t.UC_HOOK_CODE, self.service, begin=pc, end=pc)
        cpu.mem_write(t.REQ, struct.pack("<4I", 0, t.EV, t.EV + 4, t.DATA))
        self.put(self.syms["g_pro_menu_state"], 0x47465839, 4)
        self.put(0x01CBFC98, 3)
        self.put(0x01CC6424, 0x102, 2)
        self.put(0x018A404B, 1)
        self.put(0x01C97F22, 2)
        self.put(t.LCD, 1024 | (768 << 16), 4)
        assert self.call("gfxp_touch_mode") == 0
        self.diag(0)

    def put(self, address, value, width=1):
        self.cpu.mem_write(address, value.to_bytes(width, "little"))

    def service(self, u, pc, size, arg):
        t = self.t
        self.calls.append(pc)
        result = t.MENU_STUBS.get(pc, 0)
        if pc == t.HELD:
            result = int(u.reg_read(t.UC_ARM_REG_R0) == self.held)
        elif pc == t.QUIET:
            result = self.free
        elif pc == t.WAIT:
            if self.timeouts:
                af, box = self.timeouts.pop(0)
                self.tick += 1
                self.put(t.TICK, self.tick, 4)
                self.put(t.AF, af)
                self.put(t.BOX, box, 2)
                result = (-50) & 0xffffffff
            else:
                u.mem_write(t.EV, bytes(60))
        u.reg_write(t.UC_ARM_REG_R0, result)
        u.reg_write(t.UC_ARM_REG_PC, u.reg_read(t.UC_ARM_REG_LR))

    def call(self, name, first=None, second=0):
        t, cpu = self.t, self.cpu
        cpu.reg_write(t.UC_ARM_REG_SP, 0x7E00000)
        cpu.reg_write(t.UC_ARM_REG_LR, t.END)
        cpu.reg_write(t.UC_ARM_REG_R0, t.REQ if first is None else first)
        cpu.reg_write(t.UC_ARM_REG_R1, second)
        cpu.emu_start(self.syms[name], t.END, count=250000)
        assert cpu.reg_read(t.UC_ARM_REG_PC) == t.END, name
        return cpu.reg_read(t.UC_ARM_REG_R0)

    def diag(self, raw, detail=None):
        state = self.call("gfxp_touch_status") & 255
        value = self.call("gfxp_diag_value", 10)  # DX_TOUCH
        assert (state, value) == (raw, detail or raw or 100), (raw, detail, state, value)

    def choose(self, mode):
        assert self.call("gfx_pro_hook_menu_commit", 0x80D, mode) == 1
        assert self.call("gfxp_touch_mode") == mode

    def trace(self):
        # Read actual RAM after the real enqueue. No BB producer or queue
        # stub, no SD task and no claim about subsequent persistence.
        count, tail, producer, lost = struct.unpack("<4I", self.cpu.mem_read(self.syms["s_blackbox"], 16))
        assert not (tail or producer or lost) and count <= 62
        assert self.call("gfxp_diag_pending") == count
        rows = self.cpu.mem_read(self.syms["bb_queue"], count * 16) if count else b""
        return [(k, a, b) for _, k, a, b in struct.iter_unpack("<4I", rows)
                if (k == 8 and a != 1) or (k == 9 and a == 4)]

    def send(self, event, af, reason, detail=None, *, dt=1, box=None, x=656):
        t = self.t
        self.tick += dt
        if event == t.TAP:
            self.finger += 1
            self.put(t.TP_ID, self.finger, 4)
        self.put(t.TICK, self.tick, 4)
        self.put(t.AF, af)
        if box is not None:
            self.put(t.BOX, box, 2)
        payload = (self.finger, x, 384, *range(9))
        packet = struct.pack("<15I", event, 0, 0, *payload)
        self.cpu.mem_write(t.EV, packet)
        self.cpu.mem_write(0x03362048, struct.pack("<14I", event, 0, *payload))
        waits = len(self.timeouts)
        self.calls.clear()
        assert self.call("gfx_pro_tramp_touch_ui_recv") == 0
        assert not self.timeouts and self.calls.count(t.RECV) + self.calls.count(t.WAIT) == waits + 1
        assert self.cpu.mem_read(t.EV, 60) == packet, (event, "unexpected replacement")
        self.diag(reason, detail)

    def match(self, mode, late=False):
        t = self.t
        start = len(self.trace())
        self.choose(mode)
        self.send(t.TAP, 0, 1, dt=50, box=0)
        self.send(t.DRAW, 1, 2, box=0 if late else 4)
        if late:
            if mode == 2:
                self.timeouts.append((1, 4))  # late box on a timed receive
                self.send(0x8046, 1, 2)
            else:
                self.send(0x8046, 1, 2, box=4)
            self.send(t.DRAW, 1, 2)  # stable search does not repeat the decision
        self.send(t.DRAW, 2, 11 if mode == 1 else 9)
        expected = [(8, 2, 1), (8, 2, 2), (8, 2, 11 if mode == 1 else 9)]
        if mode == 2:
            self.timeouts.append((2, 4))
            for key in (8, 0x808):
                self.calls.clear()
                assert self.call("gfx_pro_tramp_touch_ui_recv") == 0
                assert t.RECV not in self.calls and not self.timeouts
                assert self.calls.count(t.WAIT) == int(key == 8)
                assert struct.unpack("<15I", self.cpu.mem_read(t.EV, 60)) == (key,) + (0,) * 14
                self.diag(10)
            expected += [(8, 2, 10), (9, 4, 0)]
        self.send(t.DRAW, 2, 11 if mode == 1 else 10)
        assert self.trace()[start:] == expected, self.trace()


def original(t, image):
    ui = UI(t, image)
    ui.send(t.TAP, 0, 0)
    ui.match(1)
    ui.match(2)
    ui.send(t.TAP, 0, 7)
    ui.send(t.TAP, 0, 8, 20, dt=50)
    ui.send(t.TAP, 0, 1, dt=50, box=0)
    ui.send(t.DRAW, 1, 2, box=4)
    ui.send(t.DRAW, 0, 4, 23)
    ui.send(t.DRAW, 2, 4, 23)
    ui.choose(0)
    ui.send(t.TAP, 0, 4, 23)
    assert ui.trace()[-7:] == [(8, 2, 7), (8, 2, 8), (8, 3, 20), (8, 2, 1),
                               (8, 2, 2), (8, 2, 4), (8, 3, 23)]


def late_box(t, image):
    ui = UI(t, image)
    ui.send(0xB00D, 0, 0)
    ui.choose(1)
    for ev in (0xB00D, 0xB00C, 0xB010, 0xB011):
        ui.send(ev, 0, 0, 24)
    assert not ui.trace()
    ui.match(1, True)
    ui.send(0xB00C, 2, 11)
    ui.match(2, True)
    ui.send(0xB010, 2, 10)
    assert ui.trace().count((9, 4, 0)) == 1


def rejected(t, image):
    ui = UI(t, image)
    ui.choose(2)
    for detail, address, bad, normal, width in (
        (12, None, 7, 0, 0), (13, 0x01C97EBC, 1, 0, 1),
        (14, 0x01C97F22, 8, 2, 1), (15, 0x01C97F28, 1, 0, 1),
        (16, t.LCD, 1280 | (960 << 16), 1024 | (768 << 16), 4),
        (17, 0x01CC27BC, 1, 0, 1), (18, 0x018A4074, 128, 0, 1),
        (19, None, 0, 0, 0), (20, t.BOX, 4, 0, 2),
    ):
        if address is not None:
            ui.put(address, bad, width)
        else:
            ui.held = bad
        ui.send(t.TAP, 0, 8, detail, dt=50, x=159 if detail == 19 else 656)
        assert ui.trace()[-2:] == [(8, 2, 8), (8, 3, detail)]
        if address is not None:
            ui.put(address, normal, width)
        else:
            ui.held = 0
    assert len(ui.trace()) == 18


def unsafe_sequences(t, image):
    ui = UI(t, image)
    ui.choose(2)

    def start():
        ui.send(t.TAP, 0, 1, dt=50, box=0)
        ui.send(t.DRAW, 1, 2)

    def blocked(detail):
        ui.send(t.DRAW, 2, 4, detail)
        assert ui.trace()[-2:] == [(8, 2, 4), (8, 3, detail)]

    start()
    ui.send(t.DRAW, 2, 4, 21, box=4)   # no first movement on the lock sample
    blocked(21)
    start()
    ui.send(t.DRAW, 1, 4, 21, box=5)   # wrong point
    blocked(21)
    start()
    ui.send(t.DRAW, 1, 2, box=4)
    ui.send(t.DRAW, 1, 4, 21, box=3)   # cannot retarget a latched box
    blocked(21)
    start()
    ui.put(t.TP_ID, ui.finger + 1, 4)
    ui.send(t.DRAW, 1, 4, 18, box=4)
    blocked(18)
    start()
    ui.send(t.DRAW, 1, 2, box=4)
    ui.send(t.DRAW, 2, 9)
    ui.send(t.DRAW, 2, 4, 22)          # queued real event wins, even after lock
    blocked(22)
    start()
    ui.send(t.DRAW, 1, 2, box=4)
    ui.send(t.DRAW, 2, 9)
    ui.free = 0
    ui.timeouts.append((2, 4))
    blocked(17)                        # storage busy at final recheck
    ui.free = 1
    start()
    ui.send(t.DRAW, 2, 3)              # no box at all
    start()
    ui.send(t.DRAW, 1, 5, box=4, dt=119)
    ui.send(t.TAP, 0, 1, dt=50, box=0)
    ui.send(t.DRAW, 0, 6, box=4)       # idle move before search remains unsafe
    ui.send(t.DRAW, 1, 6)
    ui.send(t.DRAW, 2, 6)
    assert not any(k == 9 or (a == 2 and b in (10, 11)) for k, a, b in ui.trace())


def main(arg):
    job = ((WORK / arg) if arg.startswith("run-") else Path(arg)).resolve(strict=True)
    assert job.parent == WORK and job.name.startswith("run-")
    check_menu(job)
    t = harness(job)
    for slot in "ab":
        image = t.Elf32Image(job / f"kit/_build/gfx100s_pro_slot_{slot}.elf")
        original(t, image)
        late_box(t, image)
        rejected(t, image)
        unsafe_sequences(t, image)
        print(f"{slot}: original and late SEARCH TEST T11 no S2, SHOT T10 one down/up each;"
              " OFF, repeat, stale, timeout, lock-only move, changed box/contact, queue and card guards;"
              " T12..23 BB 8/2+8/3, T24 display only")
    print("PASS TOUCH /", job.name)


if __name__ == "__main__":
    main(sys.argv[1])
