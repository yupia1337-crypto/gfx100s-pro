"""Read-only ARM replay of the resident 0.26.03 touch menu and UI queue."""
import argparse
import json
from pathlib import Path
import re
import struct
import sys

if not __debug__:
    raise RuntimeError("Assertions are required")
PRO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRO))
from field25 import test_touch as old
from field25.test_ui import text_at, contact, setting, read
from field26.test_ui import language


def direct(u, cancel=False, return_only=False):
    """Use the same list/open, cursor and return actions as the prior fixture.
    Only OK can publish DIRECT. Check the real getter after each transition."""
    u.put(old.OPEN, 1)
    u.put(old.LIST, u.parent, 4)
    assert u.get(old.TOUCH) == 0
    u.keypad(old.OK)
    u.put(old.LIST, u.table, 4)
    def store(i):
        u.put(old.LIST+8, i, 4)
        assert u.call("gfx_pro_hook_menu_commit", old.TOUCH, i) == 1
    store(0)
    u.keypad(old.UP)
    store(3)
    assert u.call("gfxp_touch_mode") == 0
    u.keypad(old.BACK if cancel else old.OK)
    if not cancel and not return_only:
        store(3)
    u.put(old.LIST,u.parent,4)
    assert u.get(old.TOUCH) == (0 if cancel else 3)
    u.put(old.OPEN,0)
    u.put(old.LIST,0,4)
    if not cancel:
        u.diag(0,27)
        u.panel(27)


def down(u,x=656,y=384,*,finger=5,box=0,af=0):
    t=u.t
    u.tick+=60
    u.put(t.TICK,u.tick,4)
    u.put(t.TP_ID,finger,4)
    u.put(t.TP_ID-6,x,2)
    u.put(t.TP_ID-4,y,2)
    u.put(t.AF,af)
    u.put(t.BOX,box,2)
    u.put(t.TP_ID-2,1)
    assert u.call("gfx_pro_hook_tp_gate")==1


def lift(u):
    u.put(u.t.TP_ID-2,3)
    assert u.call("gfx_pro_hook_tp_gate")==1


def packet(u,event=None,*,finger=5,x=656,y=384,af=0,box=0,dt=1):
    t=u.t
    if event is None:
        event=t.TAP
    u.tick+=dt
    u.put(t.TICK,u.tick,4)
    u.put(t.AF,af)
    u.put(t.BOX,box,2)
    raw=struct.pack("<15I",event,0,0,finger,x,y,x,y,*([0]*7))
    u.cpu.mem_write(t.EV,raw)
    # The previous UI fixture mirrors an incoming event in both the regular
    # and timed receive buffers. A pending touch always checks the latter.
    u.cpu.mem_write(0x03362048,raw[:8]+raw[12:])
    u.calls.clear()
    assert u.call("gfx_pro_tramp_touch_ui_recv")==0
    return read(u.cpu,t.EV)


def counts(u):
    return u.trace().count((9,4,0))


def deliver(u,af=0,box=0,change=False):
    t=u.t
    assert not counts(u)
    u.timeouts=[(af,box)]
    for key in (8,0x808):
        u.calls.clear()
        assert u.call("gfx_pro_tramp_touch_ui_recv")==0
        assert u.calls.count(t.WAIT)==int(key==8) and t.RECV not in u.calls
        assert not u.timeouts
        assert struct.unpack("<15I",u.cpu.mem_read(t.EV,60))==(key,)+14*(0,)
        u.diag(10)
        if change and key==8:
            u.put(old.OPEN,1)
            u.free=0
    assert counts(u)==1
    assert packet(u,t.DRAW,af=af,box=box)==t.DRAW
    assert counts(u)==1


def early(make):
    for mode in (1,2):
        for locked in (False,True):
            u=make(mode)
            down(u)
            assert packet(u,0xb00d)==0xb00d
            lift(u)
            if locked:
                assert packet(u,0xb00c,af=1,box=4)==0xb00c
                assert not counts(u)
            assert packet(u,af=2 if locked else 1,box=4)==u.t.TAP
            if not locked:
                u.diag(2)
                assert packet(u,u.t.DRAW,af=2,box=4)==u.t.DRAW
            if mode==1:
                u.diag(11)
                assert not counts(u)
            else:
                u.diag(9)
                deliver(u,2,4)
    for case in ("no-search","unmoved","stale","wrong","moved","gesture","dial","expired"):
        u=make(2)
        down(u,box=4 if case=="unmoved" else 0,af=int(case=="stale"))
        lift(u)
        if case!="no-search":
            packet(u,0xb00c,af=1,box=3 if case=="wrong" else 4)
        if case=="gesture":
            packet(u,0xb011,af=1,box=4)
        if case=="dial":
            u.put(0x01cc0aa7,1)
        packet(u,af=2,box=3 if case=="moved" else 4,dt=121 if case=="expired" else 1)
        packet(u,u.t.DRAW,af=2,box=4)
        assert not counts(u) and not any(e[1:]==(2,9) for e in u.trace()),case
    print("AF-S: early SEARCH, SEARCH before TAP then LOCK, TEST T11, SHOT T10, eight refusals")


def taps(make):
    for af in (0,2):
        u=make(3)
        down(u,x=512,af=af)
        lift(u)
        assert packet(u,x=512,af=af)==0
        n=read(u.cpu,u.syms["s_blackbox"])
        rows=struct.iter_unpack("<4I",u.cpu.mem_read(u.syms["bb_queue"],n*16))
        assert [r[1:] for r in rows if r[1]==19]==[(19,3,1)]
        u.diag(1)
        deliver(u,af,0,change=af==2)
        if not af:
            packet(u,x=512,dt=70)
            u.diag(7)
            assert counts(u)==1
    for ev in range(0xb00e,0xb017):
        if ev==0xb00f:
            continue
        u=make(3)
        down(u)
        lift(u)
        assert packet(u,ev)==ev
        packet(u)
        assert packet(u,u.t.DRAW)==u.t.DRAW
        assert not counts(u) and (8,2,1) not in u.trace(),hex(ev)
    for case in ("missing","edge","changed","distant","slip","two","expired","dial","movie",
                 "movie-ui","evf","busy","held","search","off","menu","wrong-mode"):
        u=make(3)
        t=u.t
        if case!="missing":
            down(u,x=159 if case=="edge" else 656)
            if case=="slip":
                u.put(t.TP_ID-6,512,2)
            if case=="two":
                u.put(t.TP_ID+10,1)
            lift(u)
        else:
            u.put(t.TP_ID,5,4)
        for cond,addr,val,w in (("changed",t.TP_ID,8,4),("dial",0x01cc0aa7,1,1),
                ("movie",0x01cbf518,1<<26,4),("movie-ui",0x01c97eb8,44,1),
                ("evf",t.LCD,1280|(960<<16),4),("off",0x018a404b,0,1),
                ("menu",old.OPEN,1,1),("wrong-mode",0x01c97f22,8,1)):
            if case==cond:
                u.put(addr,val,w)
        if case=="held":
            u.held=7
        if case=="busy":
            u.free=0
        packet(u,x=752 if case=="distant" else 656,af=int(case=="search"),
               dt=120 if case=="expired" else 1)
        assert not counts(u) and (8,2,1) not in u.trace(),case
    for case in ("queue","busy","dial","key","movie","menu","new","card"):
        u=make(3)
        down(u)
        lift(u)
        assert packet(u)==0
        u.diag(1)
        if case=="queue":
            assert packet(u,7)==7
        else:
            if case=="busy": u.free=0
            if case=="dial": u.put(0x01cc0aa7,1)
            if case=="key": u.held=8
            if case=="movie": u.put(0x01cbf518,1<<26,4)
            if case=="menu": u.put(old.OPEN,1)
            if case=="new": down(u,finger=6)
            if case=="card": u.put(u.syms["g_pro_card_taken"],1,4)
            u.timeouts=[(0,0)]
            assert packet(u,u.t.DRAW)==u.t.DRAW
            assert not u.timeouts
        assert not counts(u) and (8,2,4) in u.trace(),case
    print("DIRECT: one paired S2, unchanged AF box, stale/gesture/edge/movie/busy, priority recheck")


def contact_bit(make):
    for case in ("down","held","second","back","disabled"):
        u = make(0 if case=="disabled" else 3)
        status=u.t.TP_ID-8
        u.put(status,128)
        if case=="second": u.put(u.t.TP_ID+10,1)
        down(u,x=512)
        assert not counts(u)
        if case!="held": u.put(status,0)
        u.put(u.t.TP_ID+10,0)
        lift(u)
        if case=="back": u.put(status,128)
        result=packet(u,x=512)
        if case=="down":
            assert result==0
            u.diag(1)
            deliver(u)
            assert counts(u)==1
        else:
            assert result==u.t.TAP and not counts(u) and (8,2,1) not in u.trace(),case
    print("Physical contact high at DOWN, single release on lift, held/second/return/OFF rejected")


def run(name):
    assert re.fullmatch(r"run-\d{8}-\d{6}-\d{6}",name)
    job=PRO/"work/0.26.03"/name
    assert job.resolve(strict=True)==job
    t=old.prior.harness(job)
    e=t.Elf32Image(job/"kit/_build/gfx100s_pro_slot_a.elf")
    meta=json.loads((job/"kit/resident.json").read_text("utf8"))
    base=e.syms["g_menu_str_pool"]
    region,=[r for r in meta["regions"] if r["address"]<=base<r["address"]+r["size"]]
    data=(job/"kit"/region["file"]).read_bytes()
    def part(k):
        start=e.syms[k]-region["address"]
        size=e.sym_sizes[k]
        assert 0<=start<=len(data)-size
        return data[start:start+size]
    rows,strings=part("g_gfxp_tables"),part("g_menu_str_pool")
    off,=struct.unpack_from("<H",rows,len(rows)-2)
    assert strings[off-13:off]==b"DIAG 0.26.03\0"
    assert struct.unpack_from("<10I",rows,32)==(0,0,1,0,2,0,3,0,0x7ffffffe,0)
    assert struct.unpack_from("<H",rows,1028)==(old.DIAG,)
    assert rows[1160+48*4:1160+48*5]==bytes([255])*48
    menu=rows,strings,off
    def make(mode):
        u=old.Panel(t,e,menu)
        u.cpu.mem_write(region["address"],data)
        assert u.call("gfxp_touch_mode")==0
        if mode==3:
            direct(u)
        elif mode:
            u.choose(mode)
        return u
    u=make(0)
    ptr=read(u.cpu,u.table+24)
    assert ptr==u.table+1160
    for i in range(4):
        fields=struct.unpack_from("<12I",rows,1160+i*48)
        assert fields[0]==0 and fields[3:]==(0,)*9
        assert fields[1:3]==(0x427,0x429) if not i else all(base<=a<base+8448 for a in fields[1:3])
    for on,off,expect in (("ON","OFF",("DIRECT","TAP / DIRECT")),
                          ("开","关",("直拍","单击直拍"))):
        language(u,on,off)
        assert tuple(text_at(u,read(u.cpu,ptr+144+i)) for i in (4,8))==expect
    direct(u,True)
    assert u.call("gfxp_touch_mode")==0
    assert u.call("gfx_pro_hook_menu_commit",old.TOUCH,3)==1
    assert u.call("gfxp_touch_mode")==0
    u=make(3)
    assert contact(u)==(old.OK,0)
    u.put(old.OPEN,0)
    u.put(old.LIST,0,4)
    u.put(0x01cc6424,0x102,2)
    u.tick=270
    packet(u,x=690,y=478)
    assert not counts(u) and (8,2,1) not in u.trace()
    direct(make(0),return_only=True)
    print("Four choices, bilingual DIRECT, OK/parent return/BACK, rejected out-of-list, delayed menu contact")
    early(make)
    taps(make)
    contact_bit(make)
    print("PASS TOUCH26 /",name)


if __name__=="__main__":
    ap=argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--job",required=True)
    run(ap.parse_args().job)
