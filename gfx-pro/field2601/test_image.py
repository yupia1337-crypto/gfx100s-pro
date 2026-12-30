"""Exercise final packed image with synthetic sensor data. No camera or SD access."""
import argparse, json, struct, re
import unicorn as uc
from unicorn.arm_const import (UC_ARM_REG_R0 as R0, UC_ARM_REG_SP as SP,
    UC_ARM_REG_LR as LR, UC_ARM_REG_PC as PC)
from resident import WORK, VERSION, require
import pack, focus

STOP=0x8001000
CTX=0x8020000
OUT=0x8030000
POOL=0x3aba4bc

class Camera:
    def __init__(self,image):
        m=self.m=uc.Uc(uc.UC_ARCH_ARM,uc.UC_MODE_ARM)
        m.mem_map(0,0x5000000)
        m.mem_map(0x8000000,0x200000)
        m.mem_write(0,bytes(image))
    def word(self,a,v):self.m.mem_write(a,struct.pack('<I',v))
    def put(self,a,v):self.m.mem_write(a,bytes([v]))
    def read(self,a):return self.m.mem_read(a,1)[0]
    def get(self,a):return struct.unpack('<I',self.m.mem_read(a,4))[0]
    def call(self,at,*args,end=STOP):
        m=self.m
        m.reg_write(SP,0x81ff000)
        m.reg_write(LR,STOP)
        for k,v in enumerate(args):m.reg_write(R0+k,v)
        try:m.emu_start(at,end,count=10000000)
        except uc.UcError as ex:raise RuntimeError(f'{at:x} stopped at {m.reg_read(PC):x} lr={m.reg_read(LR):x}') from ex
        require(m.reg_read(PC)==end and m.reg_read(SP)==0x81ff000,f'call {at:x} pc={m.reg_read(PC):x}')
        return m.reg_read(R0)

def film(g):
    for parent in [0x153a8dc,0x153a8fc,0x150f984,0x152a14c,0x1522c24]:
        start=g.get(parent)
        require(0xfc0000<=start<0xfe0000,'film menu range')
        rows=[]
        for k in range(32):
            v=g.get(start+k*8)
            if v==0x7ffffffe:break
            rows.append(v)
        else:raise ValueError('missing film terminator')
        want=(19,20) if parent==0x1522c24 else (2,4,34)
        require(all(rows.count(v)==1 for v in want) and not {32,33}.intersection(rows),f'{parent:x} {rows}')
    # Actual stock setting reader, synthetic bank and pre-formed work buffers.
    bank=0x8040000
    g.word(0x18c3cf0,bank)
    g.put(bank+0x22034,1)
    g.put(bank+0x22035,1)
    g.put(CTX+0x59,1)
    for live in (1,0):
        for code,lut,ptr in [(3,0,0),(13,3,0x1809c8c),(14,4,0x871000),(13,3,0x1809c8c),(14,4,0x871000)]:
            g.put(CTX+0x5a,code)
            if lut:
                require(g.call(0x2198ff8,CTX)==lut,'selector')
                require(g.call(0x2199994,CTX,live)==1,'enable')
            g.word(OUT,0xffffffff)
            g.call(0x219907c,CTX,live,OUT,OUT+1)
            pair=(g.read(OUT),g.read(OUT+1))
            require(pair==(int(not lut),lut),f'output {code}/{live} {pair}')
            if lut:
                require(g.call(0x11d5dd0,OUT,lut)==1 and g.get(OUT)==ptr,f'table {g.get(OUT):x}')
    print('PASS five menus, neutral personal state, mono -> RA -> FC -> RA -> FC: enable, route, distinct table addresses in both paths')

def tracker(g,syms):
    stats=syms['af26_stats']
    for a in (0x1c982b7,0x1c982b9,0x3adedbc):g.put(a,1)
    for a in (0x3adb9c0,0x1b08a24,0x28ed84f,0x3adec32):g.put(a,0)
    g.word(0x3ad9d84+12,639|(479<<16))
    pic=0x8060000
    g.word(0x3ade068,pic)
    row=b''.join(bytes((60+(x*3)%140,60+(x*3+1)%140,123,135)) for x in range(320))
    g.m.mem_write(pic,row*480)
    calls=[]
    def stock(m,addr,size,data):
        calls.append([m.reg_read(R0+i) for i in range(3)])
        m.reg_write(R0,0x19)
        m.reg_write(PC,m.reg_read(LR))
    g.m.hook_add(uc.UC_HOOK_CODE,stock,begin=0x25aa684,end=0x25aa684)
    def tick(n,frame):
        g.word(0x5c104,frame)
        g.word(POOL,n)
        g.m.mem_write(POOL+4,struct.pack('<5I',4,1000,280*128,200*128,0)+bytes(416))
        before=g.m.mem_read(POOL,440)
        v=g.call(focus.SITE,POOL,1,0x290b4e4,end=focus.SITE+4)
        require(v==0x19 and calls==[[POOL,1,0x290b4e4]],'face task ABI')
        calls.clear()
        if n: require(g.m.mem_read(POOL,440)==before,'native overwrite')
        return g.read(POOL)
    tick(1,1)
    tick(1,2)
    require(g.get(stats+4)==2 and g.get(stats+20)>=1,'tracking observations')
    require(tick(0,3)==1 and g.get(stats+8)==1 and g.get(POOL+4)==4,'missing short rescue')
    for k in range(4,30):tick(0,k)
    require(g.read(POOL)==0,'stale target')
    tick(1,31)
    tick(1,32)
    g.put(0x1c982b9,0)
    require(tick(0,33)==0,'disabled')
    g.put(0x1c982b9,1)
    g.word(0x3ad9d84+12,0)
    require(tick(0,34)==0 and g.get(stats+12)>=2,'invalid frame')
    print('PASS AF5 ARM: native observations preserved, heat, temporary recovery, expiry, eye off, invalid frame, stock list continuation')

def check(job):
    info=json.loads((job/'integration.json').read_text('utf8'))
    require(info['version']==VERSION and info['hardware']=='PENDING','receipt')
    image,_,_=pack._reader().unpack((job/'card/FFBOOT.BIN').read_bytes(),info['packed']['packing'])
    meta=json.loads((job/'kit/resident.json').read_text('utf8'))
    for r in meta['regions']:
        require(image[r['address']:r['address']+r['size']]==(job/'kit'/r['file']).read_bytes(),r['file'])
    g=Camera(image)
    for w in meta['words']:require(g.get(w['address'])==w['new'],w['name'])
    film(g)
    tracker(g,info['af5'])
    print('PASS IMAGE /',job.name)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--job',required=True)
    name=p.parse_args().job
    require(re.fullmatch(r'run-\d{8}-\d{6}-\d{6}',name),'job name')
    check(WORK/name)
