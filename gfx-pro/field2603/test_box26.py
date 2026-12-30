"""Offline BB/GP checks. --job takes one local 0.26.03 resident job name."""
import argparse
from contextlib import contextmanager
import csv
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

if not __debug__:
    raise RuntimeError("Run without -O")
HERE = Path(__file__).resolve().parent
PRO = HERE.parent
sys.path[:0] = [str(HERE), str(PRO), str(PRO.parent/"firmware/tools/python"), str(PRO/"capturelog")]
from field2601 import box26
from writer import test_writer as gp

BASE = PRO/"work/0.26.00"/box26.BASE
SAMPLE = PRO/"history/sd-E-02600-20261230-161931/previous/GFXLOG"
ROOT = "A:\\GFXBOX\\"
FLAG = gp.ROOT_DIR + "BLACKBOX.TXT"
COLUMNS = "version,origin,session,block,count,seq,tick10,kind,a,b,lost"
OLD = {gp.ROOT_DIR+p.name: p.read_bytes() for p in SAMPLE.iterdir()
       if re.fullmatch(r"(?:BB|GP)\d{6}\.CSV", p.name)}
assert set(OLD) == {gp.ROOT_DIR+f"BB{i:06}.CSV" for i in range(1,1342)} | {
    gp.path(i) for i in range(1,23)}


def page(index):
    assert 1 <= index <= 9999
    return ROOT + f"BB{index:06}.CSV"


class Disk(gp.Virtual):
    """Use the normal GP virtual driver. Demand fresh, explicit BB name checks."""
    def create(self, cb, p, mode, unused):
        name = self.g.get(p,64).split(b"\0")[0].decode("ascii")
        if not name.startswith(ROOT):
            return super().create(cb,p,mode,unused)
        assert self.task and not self.open and not self.pending and mode == 3
        assert name == page(int(name[-10:-4])) and name not in self and name not in self.creates
        assert self.opens[-3:] == [FLAG, name, name], self.opens[-5:]
        assert self.free and self.g.r8(0x03381591) == 0 and "A" in self.drives
        self.creates.append(name)
        self.number += 1
        if self.create_error:
            self._start("create",cb,7)
        else:
            self[name] = b""
            self.open = name
            self.at = 0
            self._start("create",cb,0,self.number)
        return self.number

    def advance(self, ticks=250):
        self.g.u32(gp.TICK,self.now()+ticks)
        self.idle()

    def note(self, *events):
        before = len(self.calls)
        for event in events:
            self.g.call(self.g.sym["gfxp_bb_note"],*event)
        assert len(self.calls) == before

    def state(self):
        return self.g.call(self.g.sym["gfxp_bb_status"])

    def read(self, name):
        data = self[name]
        assert 0 < len(data) <= 1024 and data.endswith(b"\r\n")
        lines = data.decode("ascii").split("\r\n")
        assert lines[0] == COLUMNS and not lines[-1]
        rows = list(csv.DictReader(lines[:-1]))
        assert 2 <= len(rows) <= 9
        for r in rows:
            assert len(r)==11 and (r["version"],r["origin"]) == ("0.26.03",self.origin)
            assert int(r["count"]) == len(rows)-1 and int(r["block"]) == int(name[-10:-4])
            assert int(r["lost"]) == 0
        assert rows[-1] == dict(rows[-2],kind="16",a="0",b="0")
        return rows[:-1]

    def bb_events(self):
        rows = [r for key in self.creates if key.startswith(ROOT) for r in self.read(key)]
        assert [int(r["seq"]) for r in rows] == list(range(1,len(rows)+1))
        assert len({r["session"] for r in rows}) == 1 and rows[0]["session"] == rows[0]["block"]
        assert all(int(r["tick10"])<=int(s["tick10"]) for r,s in zip(rows,rows[1:]))
        return [tuple(int(r[k]) for k in ("kind","a","b")) for r in rows]


@contextmanager
def machine(target, existing=None):
    g = gp.Guest(gp.LIB,b"",b"")
    try:
        if target.is_dir():
            kit = target/"kit"
            g.sym = gp.read_elf_syms(kit/"_build/gfx100s_pro_slot_a.elf")
            fields = {"file","regions","address","size"}
            regions = json.loads((kit/"resident.json").read_text("utf8"),
                                 object_hook=lambda d:{k:v for k,v in d.items() if k in fields})["regions"]
            assert regions
            for r in regions:
                path = kit/r["file"]
                assert path.resolve().parent == kit and path.stat().st_size==r["size"]
                g.put(r["address"],path.read_bytes())
            card = target/"card"
        else:
            gp.load(g,target)
            card = BASE/"card"
        g.u32(0x898FF8,0x899000)
        d = Disk(g)
        d.origin = "CAMERA" if target.is_dir() else "SIM"
        d.update(OLD)
        if existing:
            d.update(existing)
        d[FLAG] = (card/"GFXLOG/BLACKBOX.TXT").read_bytes()
        d[gp.MARKER] = (card/"GFXLOG/ENABLE.TXT").read_bytes()
        assert d[FLAG] == box26.MARKER and d[gp.MARKER] == b"GFXPRO-CAPTURE-0.08.00\n"
        d.drives = "AB"
        g.on(0x00057E58,lambda *_:gp.TASK if d.task else 1)
        g.put(0x01CC6424,struct.pack("<H",0x102))
        yield d
        d.check()
        assert not d.open and not d.pending and not d.lost
        assert not g.w32(g.sym["g_pro_card_taken"]) and not g.w32(g.sym["g_pro_card_stuck"])
        assert not any(name.startswith(gp.ROOT_DIR+"BB") for name in d.opens)
        assert all(d[name] is old for name,old in OLD.items())
        assert all(d[name] is old for name,old in (existing or {}).items())
    finally:
        g.ok(gp.LIB.uc_close(g.uc))


def exercise(target):
    boot = [(12,26,i) for i in range(1,7)]
    focus = [(8,2,11),(8,2,8),(8,3,12),(8,2,10),(9,4,0),(8,2,8),(8,3,23)]
    with machine(target) as d:
        assert d.state()==0
        d.idle()
        d.note(*boot,(5,8,0x80d03),*focus)
        assert d.enqueue(1,route=1,num=71,filename="_DSF0071.JPG")
        d.advance()
        d.advance()
        assert d.state()==1 and d.counts==(1,0,0)
        assert d.creates==d.writes and d.creates[:2]==[gp.path(23),page(1)], d.creates
        row, = d.rows(23)
        assert (row["version"],row["route"],row["filename"])==("0.08.00","B","_DSF0071.JPG")
        assert row["origin"]==d.origin
        events = d.bb_events()
        assert events[:2]==[(1,0,0),(14,0,0)]
        assert [e for e in events if e[0] in (8,9)] == focus
        assert (5,8,0x80d03) in events and all(e in events for e in boot)
        calls = [n for n in d.opens if n==FLAG or n.startswith(ROOT)]
        assert calls[:8]==[FLAG,page(1),page(2),page(3),FLAG,page(1),page(1),page(1)]
        old = len(d.creates)
        d.note((8,2,8),(8,3,18))
        d.advance(30)
        assert len(d.creates)==old+1 and d.bb_events()[-2:]==[(8,2,8),(8,3,18)]
        prior = {n:d[n] for n in d.creates if n.startswith(ROOT)}
    with machine(target, prior) as d:
        d.idle()
        d.advance()
        assert d.state()==1 and d.creates[0]==page(len(prior)+1)
        assert d.bb_events()[1]==(14,len(prior),1), d.bb_events()
    print("PASS virtual 1341 old BB + 22 GP retained, zero legacy BB opens, three first probes, GP23/B, T10/T11, refusal, follow-up, restart")


def prior_check(target):
    # Input pages are constructed locally, never copied to the output package.
    def fixture(events):
        data = [(1,0,0),(14,0,0),*events]
        assert 2 <= len(data) <= 8
        origin = "CAMERA" if target.is_dir() else "SIM"
        lines = [COLUMNS]
        for i,(k,a,b) in enumerate(data+[(16,0,0)],1):
            seq = min(i,len(data))
            lines.append(f"0.26.03,{origin},1,1,{len(data)},{seq},{seq},{k},{a},{b},0")
        return ("\r\n".join(lines)+"\r\n").encode("ascii")

    boot = fixture([(12,26,i) for i in range(1,7)])
    previous=boot.replace(b"0.26.03,",b"0.26.01,")
    samples = [(previous,1),(previous.replace(b"0.26.01,",b"0.26.03,",1),4),(boot,1), (boot[:-5],4), (b"",4),
               (fixture([(5,8,0x80d03),(8,2,11),(8,3,12),(8,3,23)]),1)]
    for e in [(12,26,0),(12,26,7),(5,8,0x80d04),(5,8,0x80f03),(8,2,12),(8,3,11)]:
        samples.append((fixture([e]),4))
    samples.append((fixture([(19,1,1),(19,2,12),(19,3,23)]),1))
    for invalid in [(19,0,1),(19,4,12),(19,1,0),(19,3,11),(19,3,24)]:
        samples.append((fixture([invalid]),4))
    samples += [(boot.replace(b"0.26.03,",b"0.26.02,"),1),
                (fixture([(5,9,270),(5,8,0x8300e),(5,10,270),(18,10,270),(18,7,58),(17,16,5)]),1)]
    for bad in [(5,9,271),(5,8,0x8300f),(5,10,271),(18,7,61),(18,10,0),(17,16,6)]:
        samples.append((fixture([bad]),4))
    for old in (b"0.26.01,",b"0.26.02,"):
        for new in [(5,9,109),(5,8,0x83006),(18,7,25),(17,16,4)]:
            samples.append((fixture([new]).replace(b"0.26.03,",old),4))
    for raw,status in samples:
        with machine(target,{page(1):raw}) as d:
            d.idle()
            d.advance()
            assert d.creates[0]==page(2) and d.bb_events()[1]==(14,1,status),d.bb_events()
    # A real, newer local choice supersedes a valid preference from the prior page.
    for current in (0,1):
        with machine(target,{page(1):fixture([(5,9,2)])}) as d:
            pref = d.g.sym["gfxp_wall_pref"]
            if current:
                d.g.u32(pref,current)
            d.idle()
            d.advance()
            assert d.g.w32(pref)==(current or 2)
            assert (5,9,current or 2) in d.bb_events()
    for choice in (1,3,4,5,6,107,108):
        old_page=fixture([(5,9,choice)]).replace(b"0.26.03,",b"0.26.01,")
        with machine(target,{page(1):old_page}) as d:
            d.idle()
            d.advance()
            normalized=2+3*((choice-1)//3)
            assert d.g.w32(d.g.sym["gfxp_wall_pref"])==normalized
            assert (5,9,normalized) in d.bb_events()
    print("PASS prior: 12/26/1..6, DIRECT, T ranges, invalid neighbours, truncated pages, wallpaper and current preference")


def stops(target):
    for action in ("disabled","wrong","io","foreign","race","corrupt","exit"):
        existing = {page(1):b"other data"} if action=="foreign" else {}
        with machine(target,existing) as d:
            if action=="disabled":
                del d[FLAG]
            elif action=="wrong":
                d[FLAG] += b" "
            elif action=="io":
                d.read_error = (page(1),5)
            elif action=="race":
                def collide(op):
                    if op=="open" and d.opens[-2:]==[FLAG,page(1)] and d.opens.count(page(1))==2:
                        d[page(1)] = b"other writer"
                    return 0
                d.after_answer = collide
            elif action=="corrupt":
                d.corrupt_readback = True
            d.idle()
            d.note((8,2,8),(8,3,12))
            if action=="exit":
                d.note((4,1,0))
            d.advance()
            assert d.state()=={"disabled":2,"exit":5}.get(action,4), (action,d.state(),d.creates)
            if action=="corrupt":
                assert d.writes==[page(1)]
            else:
                assert not d.creates and not d.writes
            if action=="race":
                assert d[page(1)]==b"other writer"
            if action=="exit":
                assert not any(n==FLAG or n.startswith(ROOT) for n in d.opens)
            if action=="disabled":
                assert d.enqueue(1)
                d.advance()
                assert d.writes==[gp.path(23)] and d.counts==(1,0,0)
    print("PASS opt-out + independent GP, bad flag, read error, foreign page, name race, bad readback, final stop")


def queue(target, cap):
    with machine(target) as d:
        def push(k,a,b):
            d.g.put(gp.EVENT,struct.pack("<4I",d.now(),k,a,b))
            return d.g.call(d.g.sym["gfxp_blackbox_enqueue"],gp.EVENT)
        for i in range(cap-2):
            assert push(8,2,1)==1, i
        assert push(8,2,1)==0
        assert push(3,1,0)==1 and push(4,1,0)==1 and push(4,1,0)==0
        assert d.state()==5 and not d.calls
    with machine(target) as d:
        d.idle()
        seq = [(8,2,i%11+1) for i in range(cap+24)]
        for part,total in ((seq[:cap-10],cap-10),(seq[cap-10:],len(seq))):
            d.note(*part)
            for _ in range(len(part)//5+2):
                d.advance()
                if len([v for v in d.bb_events() if v[0]==8]) >= total:
                    break
        assert [e for e in d.bb_events() if e[0]==8]==seq
    print(f"PASS FIFO {cap}, two power reserves, no I/O at enqueue, ordered wrap")


def owner_upgrade(job):
    # Use a private, volatile disk and intercept only the physical LCD request.
    # The real wall loader, date config, BB tail and GP writer run unchanged.
    history=PRO/'history'
    folder=history/'field-0.26.01-20261230-210233/GFXBOX'
    previous=history/'sd-E-02601-20261230-165234/previous'
    card={ROOT+file.name:file.read_bytes() for file in folder.glob('BB*.CSV')}
    assert len(card)==519 and card[page(104)]==b''
    for name in ('GFXWALL.BIN','GFXCFG.BIN'):
        card["A:\\"+name]=(previous/name).read_bytes()
    with machine(job,card) as d:
        requests=[]
        d.g.on(d.g.sym['gfxp_wall_request'],lambda *_:requests.append(True) or 0)
        d.idle()
        d.advance()
        assert requests and d.g.w32(d.g.sym['gfxp_wall_pref'])==2
        assert d.g.w32(d.g.sym['wall_cfg'])==d.g.w32(d.g.sym['wall_code'])==1
        assert d.g.w32(d.g.sym['wall_date'])==0
        assert d.creates[0]==page(520) and (5,9,2) in d.bb_events()
        assert d.enqueue(1,lut=13,source=1,route=1,num=75,filename="_DSF0075.JPG")
        d.advance()
        row,=d.rows(23)
        assert row['lut']=='37',row
    print('PASS virtual upgrade from BB519, existing WALL01 positive, calendar auto, GP Y25')

def run(target, cap):
    exercise(target)
    prior_check(target)
    stops(target)
    queue(target,cap)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", help="run-YYYYMMDD-HHMMSS-ffffff (offline 0.26.03 job only)")
    args = parser.parse_args()
    if args.job is None:
        parser.error("provide a 0.26.03 job")
    else:
        assert re.fullmatch(r"run-[0-9]{8}-[0-9]{6}-[0-9]{6}",args.job)
        job = PRO/"work/0.26.03"/args.job
        assert job.resolve(strict=True)==job and (job/"card/GFXBOX").is_dir()
        writer = (job/"src/payload/src/gfxp_blackbox_writer.inc").read_text("utf8")
        assert "BB_CAP = 160, BB_BATCH" in writer
        run(job,160)
        owner_upgrade(job)
        print("PASS BOX26 /",job.name)
