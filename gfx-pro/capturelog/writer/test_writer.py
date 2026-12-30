"""Public card worker and writer in a blank Unicorn guest. Only virtual card I/O.
SPDX-License-Identifier: GPL-2.0-only
"""
from __future__ import annotations
import argparse
import csv
import ctypes
from contextlib import contextmanager
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
BASE=ROOT/'camera-lut/upstream'
TOOLS=ROOT/'firmware/tools/android-ndk-r27d/toolchains/llvm/prebuilt/windows-x86_64/bin'
sys.path[:0]=[str(HERE.parent),str(BASE)]
from writer import overlay
import unicorn
from packer.build_payload import read_elf_syms
from tests.card_files import Card,TASK,MODE,TICK,STACK_TOP,STACK_SIZE,WAKE,FPEXC,CLIPS
from tests.isp_guest import Guest,library,STOP,SP,PC,LR,CPSR

ROOT_DIR='A:\\GFXLOG\\'
MARKER=ROOT_DIR+'ENABLE.TXT'
HEAD='version,origin,sequence,dropped,tick10,folder,number,kind,route,lut,lut_source,film,touch,hdf,filename,write_lost'
# Virtual memory only. DRIVER_OPEN is a guest stand-in for the file service.
DRIVER,DRIVER_OPEN,PLACES,EVENT,MSG=0x08000000,0x08001000,0x08002000,0x08003000,0x08004000
RECEIVE=0x012B6EE8
LIB=library(Path(unicorn.__file__).parent/'lib/unicorn.dll',HERE)
LIB.uc_close.argtypes=[ctypes.c_void_p]


def compile_copy(tmp):
    report=ROOT/'gfx-pro/packages/0.04.00/verification.txt'
    with report.open(encoding='utf8') as f:
        assert f.readline().strip()=='GFX PRO 0.04.00'
        job=f.readline().strip()
    src=tmp/'payload/src'
    shutil.copytree(ROOT/'gfx-pro/work/0.04.00'/job/'src/payload/src',src)
    shutil.copyfile(HERE.parent/'events/gfxp_capture_event.h',src/'gfxp_capture_event.h')
    overlay.apply(tmp)
    args=[str(TOOLS/'clang.exe'),'--target=armv7-none-eabi','-mcpu=cortex-a7','-mfpu=vfpv4-d16',
          '-mfloat-abi=softfp','-marm','-Oz','-ffreestanding','-fno-builtin','-fno-stack-protector',
          '-ffunction-sections','-fdata-sections','-mno-unaligned-access','-DPRO_CARD_FILES=1',
          '-DGFXP_CAPTURE_WRITER_TEST=1','-DPRO_HWLUT_ENABLE_LIVE_HOOKS=1','-fstack-usage']
    objects=[]
    for file in ('pro_card_load','pro_hw_lut_rawconv'):
        obj=tmp/(file+'.o')
        subprocess.run([*args,'-c',str(src/(file+'.c')),'-o',str(obj)],cwd=tmp,check=True)
        objects.append(str(obj))
    elf=tmp/'writer.elf'
    subprocess.run([str(TOOLS/'ld.lld.exe'),'-m','armelf','-Ttext','0x00e80000','--gc-sections',
                    '--entry=gfx_pro_card_receive','-u','gfxp_capture_enqueue','-u','pro_card_row',
                    '-u','pro_card_use','-u','pro_card_due',*objects,'-o',str(elf)],cwd=tmp,check=True)
    return elf


def load(g,elf):
    # Only load the linked test ELF; no camera image.
    data=elf.read_bytes()
    offset,=struct.unpack_from('<I',data,28)
    step,total=struct.unpack_from('<HH',data,42)
    for i in range(total):
        kind,at,base,_,size=struct.unpack_from('<5I',data,offset+i*step)
        if kind==1 and size:
            g.put(base,data[at:at+size])
    g.sym=read_elf_syms(elf)


def path(n):
    return ROOT_DIR+f'GP{n:06d}.CSV'


class Virtual(Card):
    """The card-dict model plus only the screenshot driver's create and write."""
    def __init__(self,g):
        super().__init__(g)
        self[MARKER]=overlay.MARKER
        self._on(DRIVER_OPEN,self.create)
        self._on(0x012B3258,self.write)
        self.creates=[]
        self.opens=[]
        self.writes=[]
        self.after_answer=lambda name:0  # delayed consumption, 10 ms ticks
        self.before_answer=lambda name:0 # card service itself was paused
        self.answered=None
        self.suspend=False
        self.frame=None
        self.skip_wake=False
        self.waits=[]
        self.corrupt_readback=False
        self.create_error=False
        self.write_error=False
        self.short=False
        self.read_error=None
        self.bad_close=False
        self.missing_zero=False
        self.other_task=False
        self.high_water=0
        g.u8(MODE,3)
        g.u32(0x019D7270,DRIVER)
        g.u32(DRIVER+0x64,DRIVER_OPEN)
        g.u32(0x00E7D554,PLACES)
        g.u32(TICK,100)
        g.put(STACK_TOP-STACK_SIZE-64,b'\xc5'*(STACK_SIZE+64))

    def _open(self,cb,p,mode,unused):
        name=self.g.get(p,64).split(b'\0')[0].decode()
        self.opens.append(name)
        if self.read_error and self.read_error[0]==name:
            self.number+=1
            self._start("open",cb,self.read_error[1])
            return self.number
        result=super()._open(cb,p,mode,unused)
        if self.missing_zero and name not in self:return 0
        return result

    def create(self,cb,p,mode,_):
        name=self.g.get(p,64).split(b'\0')[0].decode()
        assert mode==3 and self.task and not self.open and not self.pending
        number=int(name[-10:-4])
        assert 1<=number<=overlay.LIMIT and path(number)==name
        assert name not in self, 'Existing file would be overwritten'
        assert self.opens[-1]==name and self.opens.count(name)>=2
        assert name not in self.creates
        assert self.g.r8(0x03381591)==0 and self.free and 'A' in self.drives
        self.creates.append(name)
        self.number+=1
        if self.create_error:self._start('create',cb,7)
        else:
            self[name]=b''
            self.open=name
            self.at=0
            self._start('create',cb,0,self.number)
        return self.number

    def write(self,cb,fh,n,buf):
        self._mine(fh)
        assert self.open==self.creates[-1] and buf%64==0 and 0<n<=overlay.FILE_BYTES
        assert self.free and self.g.r8(0x03381591)==0
        self.writes.append(self.open)
        if self.write_error:self._start('write',cb,7)
        else:
            self[self.open]=self.g.get(buf,n-9 if self.short else n)
            # Upstream screenshot tests acknowledge via status only.
            self._start('write',cb,0)
        return 0

    def _read(self,cb,fh,n,buf):
        result=super()._read(cb,fh,n,buf)
        if self.corrupt_readback and self.open in self.creates and self.pending[-1]:
            self.pending[-1]=b'?'+self.pending[-1][1:]
        return result

    def _send(self,q,msg,*args):
        if self.skip_wake:
            assert q==TASK and self.g.get(msg,2)==struct.pack('<H',WAKE)
            self.skip_wake=False
            return 0
        return super()._send(q,msg,*args)

    def _close(self,cb,fh,x,y):
        if self.bad_close and self.open==path(1):
            self._start('close',cb,7)
            return 0
        return super()._close(cb,fh,x,y)

    def _receive(self,q,msg,wait,x):
        assert q==TASK and self.task
        self.waits.append(wait)
        if self.suspend:
            assert not self.pending and not self.wakes and not self.open
            self.frame=[(r,self.g.reg(r)) for r in (CPSR,SP,LR,FPEXC,*range(66,79))]
            self.suspend=False
            return STOP,q
        if self.answered:
            self.g.u32(TICK,self.now()+self.after_answer(self.answered))
            self.answered=None
        if self.pending and not self.wakes:
            self.g.u32(TICK,self.now()+self.before_answer(self.calls[-1]))
        if wait==overlay.IDLE_MS and self.other and not self.wakes:
            assert not self.open and not self.pending
            self.g.put(msg,struct.pack('<HBBI',self.other.pop(),0,TASK,0))
            return 0
        if self.open and self.pending is None and self.g.w32(self.g.sym['g_pro_card_stuck']):
            assert wait==0xffffffff and self.other
            self.g.put(msg,struct.pack('<HBBI',self.other.pop(),0,TASK,0))
            return 0
        if self.open and self.wakes and self.pending is None:
            # A finished callback woke task 146 to start its *next* step.
            # Unlike the upstream reader the callback does not start an I/O.
            assert q==TASK and self.task and 0<wait<=100
            assert self.g.w32(self.g.sym['g_pro_card_taken'])==1
            self.wakes-=1
            self.g.put(msg,struct.pack('<HBBI',WAKE,0,TASK,0))
            return 0
        if self.open and self.pending is None:
            assert 0<wait<=100 and self.g.w32(self.g.sym['g_pro_card_taken'])==1
            self.g.u32(TICK,self.now()+wait//10)
            return 0xffffffce
        if self.other_task:
            self.other_task=False
            self.g.put(msg,struct.pack('<HBBI',0x18F4,0,TASK,0))
            return 0
        prior=self.pending
        result=super()._receive(q,msg,wait,x)
        if prior and self.pending is None:
            self.answered=self.calls[-1]
        return result

    def enqueue(self,seq,kind=1,route=0,folder=100,num=None,lut=6,source=1,film=0,touch=2,hdf=0,
                dropped=0,ticks=None,filename=None):
        if num is None:num=seq
        if filename is None:filename=f'DSCF{num:04d}.'+('JPG' if kind==1 else 'RAF')
        if ticks is None:ticks=100+seq*50
        event=struct.pack('<12I13s3x',seq,ticks,folder,num,kind,route,lut,source,film,touch,hdf,
                          dropped,filename.encode('ascii'))
        self.g.put(EVENT,event)
        before=len(self.calls)
        result=self.g.call(self.g.sym['gfxp_capture_enqueue'],EVENT)
        self.check()
        assert len(self.calls)==before
        self.g.put(EVENT,b'\xff'*64)  # writer must not retain the pointer
        return result

    def worker(self,limit=3000,until=None,suspend=False):
        """Run the real receive entry repeatedly, as the stock task does."""
        g=self.g
        self.task=True
        self.number_of_task(TASK)
        self.suspend=suspend
        for _ in range(limit):
            start=RECEIVE if self.frame else g.sym['gfx_pro_card_receive']
            regs=self.frame or ((CPSR,0x53),(SP,STACK_TOP-32),(LR,STOP),(FPEXC,0),(66,TASK),(67,MSG),(68,0xffffffff))
            self.frame=None
            for r,v in regs:
                g.reg(r,v)
            # One actual 33^3 LUT read can span all its pieces in a single
            # receive, as in the existing card loader replay.
            g.ok(g.lib.uc_emu_start(g.uc,start,STOP,0,100_000_000))
            self.check()
            if self.frame:
                assert suspend and not self.suspend
                break
            assert g.reg(PC)==STOP and g.reg(SP)==STACK_TOP-32 and not g.reg(FPEXC) and not self.lost
            assert g.get(STACK_TOP-STACK_SIZE-64,64)==b'\xc5'*64
            used=STACK_SIZE-len(g.get(STACK_TOP-STACK_SIZE,STACK_SIZE).lstrip(b'\xc5'))
            self.high_water=max(self.high_water,STACK_SIZE-used)
            if until and until():break
            if g.reg(66)==0 and self.g.get(MSG,2)==b'\xf4\x18':break
        else:raise AssertionError(('task failed to yield',self.calls[-8:]))
        self.task=False
        g.reg(FPEXC,1<<30)
        self.number_of_task(1)

    @property
    def counts(self):
        return tuple(self.g.w32(self.g.sym['gfxp_capture_'+n]) for n in ('written','write_lost','write_error'))

    def idle(self):
        self.other[:]=[0x18F4]
        self.worker()
        assert not self.other
        assert not self.open and not self.pending
        assert self.g.w32(self.g.sym['g_pro_card_taken'])==0

    def rows(self,n=1):
        value=self[path(n)]
        assert len(value)<=overlay.FILE_BYTES and value.endswith(b'\r\n')
        lines=value.decode('ascii').split('\r\n')
        assert lines[0]==HEAD and not lines[-1] and 1<=len(lines)-2<=8
        return list(csv.DictReader(lines[:-1]))


@contextmanager
def machine(elf,slot='a'):
    if elf.is_dir():
        g=Guest(LIB,b'',b'',elf,slot,hooks=False)
    else:
        g=Guest(LIB,b'',b'')
        load(g,elf)
    try:
        yield Virtual(g)
    finally:
        g.ok(LIB.uc_close(g.uc))


def demo(elf,slot='a'):
    with machine(elf,slot) as c:
        assert c.enqueue(1,route=0,num=41)
        assert c.enqueue(2,kind=2,route=3,num=42,lut=0,source=0,film=34,touch=0,hdf=1)
        assert c.enqueue(3,route=2,num=43,lut=6,source=2,film=0,touch=1,hdf=2)
        assert c.enqueue(5,route=1,num=45,lut=0xffffffff,source=0xffffffff,film=0xffffffff,
                         touch=0xffffffff,hdf=0xffffffff,dropped=1,filename='')
        c.idle()
        assert c.counts==(4,0,0)
        rows=c.rows()
        origin='CAMERA' if elf.is_dir() else 'SIM'
        assert all(r['origin']==origin and r['version']=='0.08.00' and len(r)==16 for r in rows)
        assert [r['route'] for r in rows]==['A','RAF_A_JPG_B','AB','B']
        assert [r['lut_source'] for r in rows]==['SD','OFF','RAM','']
        assert [r['filename'] for r in rows]==['DSCF0041.JPG','DSCF0042.RAF','DSCF0043.JPG','']
        assert rows[3]['dropped']=='1' and rows[3]['film']==''
        assert c.creates==c.writes==[path(1)] and c[MARKER]==overlay.MARKER
        print('PASS CSV, asynchronous receipt, actual readback, stack <=',c.high_water,'bytes')
        return c[path(1)]


def scheduling(elf,slot):
    with machine(elf,slot) as c:
        c.worker(suspend=True)
        assert c.waits==[overlay.IDLE_MS] and not c.calls and not c.creates
        c.skip_wake=True
        start=c.now()
        assert c.enqueue(1) and not c.wakes and not c.skip_wake
        c.worker(until=lambda:c.counts[0])
        assert overlay.IDLE_MS<=10*(c.now()-start)<overlay.IDLE_MS+500
        c.idle()
        assert c.counts==(1,0,0) and c.rows()[0]['sequence']=='1'
        assert c.enqueue(2)
        c.other_task=True
        c.worker()
        assert not c.other_task and c.g.get(MSG,2)==b'\xf4\x18'
        c.idle()
        assert c.counts==(2,0,0)
    with machine(elf,slot) as c:
        assert c.enqueue(1)
        def ignore_callback_wake(operation):
            if operation=='read':c.skip_wake=True
        c.before=ignore_callback_wake
        c.idle()
        assert c.counts==(1,0,0) and c.rows()[0]['sequence']=='1'
    with machine(elf,slot) as c:
        assert c.g.call(c.g.sym['gfxp_capture_enqueue'],0)==0
        assert not c.enqueue(0) and not c.enqueue(1,kind=0)
        c.g.u32(c.g.sym['s_capture_log']+8,1)
        assert not c.enqueue(1) and not c.wakes
        c.g.u32(c.g.sym['s_capture_log']+8,0)
        for seq in range(1,33):assert c.enqueue(seq)
        assert not c.enqueue(33) and not c.calls
        c.delay=lambda op:4
        c.idle()
        assert c.counts==(32,0,0)
        assert c.writes==[path(i) for i in range(1,5)]
        rows=[r for i in range(1,5) for r in c.rows(i)]
        assert [int(r['sequence']) for r in rows]==list(range(1,33))
        assert not c.enqueue(32) and not c.enqueue(22)
        assert c.enqueue(34,dropped=1) and not c.enqueue(34)
        c.idle()
        assert c.counts==(33,0,0) and c.rows(5)[0]['dropped']=='1'
    print('PASS asleep first shot, lost producer and callback wakes, stock message, bounded 32 entries, order and duplicates')


def fields(elf,slot):
    with machine(elf,slot) as c:
        bad=('USER0001.JPG','=5*20002.JPG','_DSF0005.JPG','DSCF0004.RAF','DSCF0005.JPGX','../FILM0.JPG')
        for seq,filename in enumerate(bad,1):
            assert c.enqueue(seq,filename=filename)
        assert c.enqueue(7,filename='_DSF0007.JPG',route=4,lut=9,source=2)
        assert c.enqueue(8,folder=99,num=0,film=4,route=10,touch=3,hdf=4,lut=3,source=0)
        c.idle()
        rows=c.rows()
        assert [r['filename'] for r in rows]==['']*6+['_DSF0007.JPG','']
        assert [r['number'] for r in rows[:6]]==list('123456')
        assert all(r['folder']=='100' for r in rows[:6])
        assert not rows[6]['lut_source'] and not rows[6]['route']
        assert not any(rows[7][key] for key in ('folder','number','filename','route','film','touch','hdf','lut','lut_source'))
        assert not any(s.encode('ascii') in c[path(1)] for s in bad)
    with machine(elf,slot) as c:
        for n in range(8):
            assert c.enqueue(4294967288+n,kind=2,route=3,num=9999,folder=999,
                             lut=8,source=2,film=37,touch=2,hdf=3,dropped=0xffffffff,ticks=0xffffffff)
        c.idle()
        rows=c.rows()
        assert len(rows)==8 and rows[-1]['sequence']==str(0xffffffff)
        assert rows[-1]['tick10']==rows[-1]['dropped']==str(0xffffffff)
        assert len(c[path(1)])<=overlay.FILE_BYTES
    print('PASS DCF number survives custom prefix, filename whitelist, blanks, maximum numeric fields')


def search(elf,slot):
    for n in (0,1,256,1000,1537,4096,overlay.LIMIT-1,overlay.LIMIT):
        with machine(elf,slot) as c:
            c.update({path(i):b'old' if i%2 else b'' for i in range(1,n+1)})
            c['A:\\DCIM\\100_FUJI\\DSCF0001.JPG']=b'photo-stand-in'
            c['B:\\GFXLOG\\GP000001.CSV']=b'other drive'
            original=dict(c)
            assert c.enqueue(1)
            c.idle()
            assert all(c[k]==v for k,v in original.items())
            if n==overlay.LIMIT:
                assert len(c.opens)<=overlay.PROBES+1
                assert c.counts==(0,1,5) and not c.creates and not c.enqueue(2)
                continue
            assert c.counts==(1,0,0) and c.creates==[path(n+1)]
            # The first MISSING may be the upper end of a bisection.
            assert c.opens.count(path(n+1))==3 and c.opens[-2:]==[path(n+1)]*2
            assert len(c.opens)<=overlay.PROBES+2 and c.rows(n+1)[0]['number']=='1'
            if n<=overlay.LIMIT-2:
                before=len(c.opens)
                assert c.enqueue(2)
                c.idle()
                assert c.creates==[path(n+1),path(n+2)]
                assert c.opens[before:]==[MARKER]+[path(n+2)]*3
    with machine(elf,slot) as c:
        c.update({path(1<<n):b'occupied' for n in range(14)})
        original=dict(c)
        assert c.enqueue(1)
        c.idle()
        assert c.creates==[path(3)] and all(c[k]==v for k,v in original.items())
    with machine(elf,slot) as c:
        # A name appears between first probe and final confirmation.
        def appear(name):
            if name=='open' and c.opens==[MARKER,path(1)]:c[path(1)]=b'other'
        c.before=appear
        assert c.enqueue(1)
        c.idle()
        assert c.creates==[path(2)] and c[path(1)]==b'other' and c.counts==(1,0,0)
    with machine(elf,slot) as c:
        c.update({path(n):b'old' for n in range(1,1301)})
        c.delay=lambda op:100  # 1 s per operation; total scan > 30 s
        assert c.enqueue(1)
        c.idle()
        assert c.now()>3100 and c.creates==[path(1301)] and c.counts==(1,0,0)
    print('PASS old 0/1/256/1000/1537/4096/8191, holes, competing name, slow scan, cursor and 8192 stop')


def pause(elf,slot):
    for key in ('playback','recording','usb','saving'):
        with machine(elf,slot) as c:
            if key=='playback':c.g.u8(MODE,1)
            if key=='recording':c.g.u32(CLIPS,1)
            if key=='usb':c.g.u8(0x03381591,1)
            if key=='saving':c.free=False
            for seq in range(1,25):assert c.enqueue(seq)
            c.worker(until=lambda:c.now()>=9400)
            assert not c.opens and c.counts==(0,0,0)
            c.g.u8(MODE,3)
            c.g.u32(CLIPS,0)
            c.g.u8(0x03381591,0)
            c.free=True
            c.idle()
            assert c.counts==(24,0,0) and [len(c.rows(n)) for n in (1,2,3)]==[8,8,8]
    with machine(elf,slot) as c:
        c.g.u8(MODE,1)
        assert c.enqueue(1)
        c.worker(until=lambda:c.now()>6100)
        c.g.u32(0x019D6F9C,1)
        c.g.u8(MODE,3)
        c.idle()
        assert c.counts==(0,1,2) and not c.opens and not c.enqueue(2)
    with machine(elf,slot) as c:
        def play_after_create(op):
            if op=='create' and len(c.creates)==1:c.g.u8(MODE,1)
        c.before=play_after_create
        assert c.enqueue(1)
        c.worker(until=lambda:c.now()>=6200)
        assert not c.writes and not c.open
        c.g.u8(MODE,3)
        c.idle()
        assert c.counts==(1,0,0) and c[path(1)]==b'' and c.writes==[path(2)]
    with machine(elf,slot) as c:
        def play_before_readback(op):
            if op=='open' and c.writes and c.opens.count(path(1))==3:c.g.u8(MODE,1)
        c.before=play_before_readback
        assert c.enqueue(1)
        c.worker(until=lambda:c.now()>=6200)
        assert c.writes==[path(1)] and not c.open and c.counts==(0,0,0)
        c.g.u8(MODE,3)
        c.idle()
        assert c.counts==(1,0,0) and c.writes==[path(1)]
    print('PASS 93 s playback/recording/USB/saving pauses, resume 24/24, changed mapping, no repeat after write')


def protection(elf,slot):
    for flag in (None,b'',overlay.MARKER[:-1],b'?'+overlay.MARKER[1:],overlay.MARKER+b'\0',overlay.MARKER[:-1]+b'\r\n'):
        with machine(elf,slot) as c:
            if flag is None: del c[MARKER]
            else:c[MARKER]=flag
            assert c.enqueue(1)
            c.idle()
            assert c.opens==[MARKER] and not c.creates and c.counts==(0,1,3)
            assert not c.enqueue(2)
    with machine(elf,slot) as c:
        assert c.enqueue(1)
        c.idle()
        del c[MARKER]
        assert c.enqueue(2)
        c.idle()
        assert c.writes==[path(1)] and c.counts==(1,1,3)
        c[MARKER]=overlay.MARKER
        assert not c.enqueue(3)
    for key in ('B-only','unmapped','missing-driver','marker-read','no-handles','false-missing','open-disabled'):
        with machine(elf,slot) as c:
            if key=='B-only':c.drives='B'
            if key=='unmapped':c.g.u32(0x019D6F9C,2)
            if key=='missing-driver':c.g.u32(0x019D7270,0)
            if key=='marker-read':c.fail='read'
            if key=='no-handles':c.full=True
            if key=='false-missing':c.missing_zero=True
            if key=='open-disabled':c.g.u32(DRIVER+0x64,0)
            c['B:\\GFXLOG\\ENABLE.TXT']=overlay.MARKER
            before=dict(c)
            assert c.enqueue(1,route=1)
            c.idle()
            assert not c.creates and dict(c)==before and c.counts[0:2]==(0,1)
            assert c.counts[2] in (1,2,3,4) and not c.enqueue(2)
            assert all(p.startswith(ROOT_DIR) for p in c.opens)
    for error in (4,5,7,8,-1):
        with machine(elf,slot) as c:
            c[path(1)]=b'private'
            c.read_error=(path(1),error)
            assert c.enqueue(1)
            c.idle()
            assert c[path(1)]==b'private' and not c.creates and c.counts==(0,1,4)
            assert not c.g.w32(c.g.sym['g_pro_card_stuck']) and not c.enqueue(2)
    with machine(elf,slot) as c:
        def busy_second_probe(op):
            if op=='open' and c.opens==[MARKER,path(1)]:
                c[path(1)]=b'changed'
                c.read_error=(path(1),5)
        c.before=busy_second_probe
        assert c.enqueue(1)
        c.idle()
        assert c.counts==(0,1,4) and not c.creates and c[path(1)]==b'changed'
    for addr in (PLACES+0x1c,PLACES+0x2c):
        with machine(elf,slot) as c:
            c.g.u32(addr,1)
            assert c.enqueue(1)
            c.idle()
            assert c.now()>=3100 and c.counts==(0,1,11) and not c.opens
            c.g.u32(addr,0)
            assert c.enqueue(2)
            c.idle()
            assert c.counts[:2]==(1,1) and c.rows()[0]['write_lost']=='1'
    print('PASS marker exact and disabled, A only, busy/error/zero handle, second probe, both open places')


def change_table(c):
    """Verify a 33-cube reaches the real stage buffer after logging errors."""
    g=c.g
    name='LUTS\\MyStyle.cube'
    c['A:\\'+name]=b'LUT_3D_SIZE 33\n'+b'1 0 0\n'*35937
    g.put(EVENT,name.encode()+b'\0')
    before=len(c.opens)
    assert g.call(g.sym['pro_card_use'],0,0x7d9,9,EVENT)==0
    c.idle()
    assert c.opens[before]=='A:\\'+name and c.calls[-1]=='close'
    assert g.call(g.sym['pro_card_due'])==1 and g.call(g.sym['pro_card_row'],0)==8
    assert g.get(g.sym['s_sd_stage'],32768)==struct.pack('<4H',4095,0,0,0)*4096


def failures(elf,slot):
    for key,code in (('create_error',6),('write_error',7),('short',9),('corrupt_readback',9)):
        with machine(elf,slot) as c:
            setattr(c,key,True)
            assert c.enqueue(1) and c.enqueue(2)
            c.idle()
            assert c.counts==(0,2,code) and not c.g.w32(c.g.sym['g_pro_card_stuck'])
            first=c.get(path(1))
            setattr(c,key,False)
            assert c.enqueue(3,dropped=4)
            c.idle()
            assert c.counts==(1,2,code) and first==c.get(path(1))
            assert c.creates==[path(1),path(2)]
            row,=c.rows(2)
            assert row['sequence']=='3' and row['write_lost']=='2' and row['dropped']=='4'
            if key=='write_error': change_table(c)
    with machine(elf,slot) as c:
        c.create_error=True
        for seq in range(1,33):assert c.enqueue(seq)
        c.idle()
        assert c.creates==[path(n) for n in (1,2,3)] and not c.writes
        assert c.counts==(0,32,6) and not c.enqueue(33)
        assert not c.g.w32(c.g.sym['g_pro_card_stuck'])
    with machine(elf,slot) as c:
        c.bad_close=True
        assert c.enqueue(1)
        c.other[:]=[0x18f4]
        c.worker()
        assert c.counts==(0,1,8) and not c.enqueue(2)
        assert c.g.w32(c.g.sym['g_pro_card_taken']) and c.g.w32(c.g.sym['g_pro_card_stuck'])
    for when in ('probe','create','write'):
        with machine(elf,slot) as c:
            def pull(name):
                if (when=='probe' and name=='open' and c.opens[-1]==path(1)) or when==name:
                    c.drives='B'
            c.before=pull
            assert c.enqueue(1)
            c.other[:]=[0x18f4]
            c.worker()
            assert c.counts==(0,1,2) and not c.enqueue(2)
            assert all(p.startswith(ROOT_DIR) for p in c.opens+c.creates+c.writes)
            if when=='probe': assert not c.creates
            if when!='write': assert not c.writes
    print('PASS creation/write failure, short/corrupt readback, 3 faults, unsafe close, disconnect, subsequent 33-cube')


def deadlines(elf,slot):
    with machine(elf,slot) as c:
        c.after_answer=lambda op:210 if op=='close' else 0
        assert c.enqueue(1)
        c.idle()
        assert c.counts==(1,0,0) and not c.g.w32(c.g.sym['g_pro_card_stuck'])
        assert c.enqueue(2)
        c.idle()
        assert c.counts==(2,0,0)
    for operation in ('open','close','write'):
        with machine(elf,slot) as c:
            c.before_answer=lambda op:210 if op==operation else 0
            assert c.enqueue(1)
            c.idle()
            assert c.counts==(0,1,10) and not c.enqueue(2)
            assert not c.g.w32(c.g.sym['g_pro_card_stuck'])
            if operation=='close':
                c.before_answer=lambda op:0
                change_table(c)
    with machine(elf,slot) as c:
        # A MISSING callback arrived when the final confirmation was fresh,
        # but by the time the consumer runs somebody else has taken the name.
        def delay_before_create(op):
            if op=='open' and c.opens==[MARKER,path(1),path(1)]:
                c[path(1)]=b'appeared while the task was asleep'
                return 210
            return 0
        c.after_answer=delay_before_create
        assert c.enqueue(1)
        c.idle()
        assert c.creates==[path(2)] and c[path(1)]==b'appeared while the task was asleep'
    for operation in ('probe','read','write','close'):
        with machine(elf,slot) as c:
            c.delay=lambda op:None if (op==operation or (
                operation=='probe' and op=='open' and c.opens[-1]==path(1))) else 1
            assert c.enqueue(1)
            c.other[:]=[0x18f4]
            c.worker()
            assert c.pending and c.counts==(0,1,10) and not c.enqueue(2)
            assert c.g.w32(c.g.sym['g_pro_card_stuck']) and c.g.w32(c.g.sym['g_pro_card_taken'])
            if operation=='probe':
                assert not c.creates
                calls=list(c.calls)
                c.pending[0]=c.now()+1
                c.other[:]=[0x18f4]
                c.worker()
                assert not c.pending and not c.creates and c.calls==calls and not c.enqueue(3)
    print('PASS on-time close consumed 2.1 s late, actual late answers, lost answers, stale MISSING, isolated late callback')


def exercise(elf,slot):
    print('Testing',('candidate '+slot.upper()) if elf.is_dir() else 'isolated writer',flush=True)
    example=demo(elf,slot)
    if not elf.is_dir():assert example==(HERE/'sample/GP000001.CSV').read_bytes()
    for check in (scheduling,fields,search,pause,protection,failures,deadlines):
        check(elf,slot)


def staged_marker(kit,card,slots):
    """Read only the shipped marker. Mutations below are on the in-memory card."""
    card=card.absolute()
    directory=card/overlay.DIRECTORY
    marker=directory/overlay.FLAG
    if (card not in (kit.parent/'card',ROOT/'gfx-pro/packages/0.08.00/card') or
            marker.resolve(strict=True)!=marker or not marker.is_file() or
            marker.stat().st_nlink!=1 or marker.stat().st_size!=len(overlay.MARKER)):
        raise ValueError('Use an independent, existing local 0.08.00 package marker')
    assert set(directory.iterdir())=={marker},'Expected an unmodified package with no photos or logs'
    data=marker.read_bytes()
    assert data==overlay.MARKER and len(data)==23
    for slot in slots:
        with machine(kit,slot) as c:
            assert c[MARKER]==data
            c[MARKER]=data
            assert c.enqueue(1,route=1,num=182,folder=105,filename='TEST0182.JPG')
            c.idle()
            row,=c.rows()
            assert row['route']=='B' and row['origin']=='CAMERA'
            assert row['folder']=='105' and row['number']=='182' and row['filename']==''
            assert c.counts==(1,0,0) and c.writes==[path(1)]
            c[MARKER]=data+b'!'
            assert c.enqueue(2)
            c.idle()
            assert c.counts==(1,1,3) and c.writes==[path(1)]
            print('PASS',slot,'23-byte package flag, direct replay, changed flag rejected')
    assert set(directory.iterdir())=={marker}


def main():
    if not __debug__:raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kit',type=Path,help='0.08.00 local kit root with paired ARM binaries and ELF files')
    parser.add_argument('--card',type=Path,help='Use the enable flag from the local candidate or package, read only')
    parser.add_argument('--slots',choices=['a','b','ab'],default='ab')
    args=parser.parse_args()
    if args.kit is not None:
        kit=args.kit.absolute()
        if (kit.resolve()!=kit or not kit.is_relative_to(ROOT/'gfx-pro') or not kit.is_dir() or
            (kit.parent/'version.txt').read_text('ascii').strip()!='0.08.00'):
            parser.error('Use an existing unredirected project 0.08.00 kit')
        if args.card:staged_marker(kit,args.card,args.slots)
        for slot in args.slots:exercise(kit,slot)
    else:
        if args.card:parser.error('--card requires --kit')
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            exercise(compile_copy(Path(temp)),'a')
    print('PASS capture writer, only virtual storage',flush=True)


if __name__=='__main__':
    main()
