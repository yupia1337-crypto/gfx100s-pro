"""Execute actual final panel submit, flush and recovery in the materialised RAM image."""
import argparse,json,re
from resident import WORK,require
import pack, panel26
from test_image import Camera, uc, R0, PC, LR

DISPLAY=0x124c9f4
FB=0x187afb4
N=38*230
MODE=0x1cbfc98
CASES=(0x124cd7c,0x124d2f0,0x124d33c,0x124d390)
TEMP=0x8030000
NUMBERS=bytes([0x26])*N
PHOTO=bytes((i*17+(i>>4))%256 for i in range(N))

def get(job):
    info=json.loads((job/'integration.json').read_text('utf8'))
    image=pack._reader().unpack((job/'card/FFBOOT.BIN').read_bytes(),info['packed']['packing'])[0]
    sym=panel26.symbols(job)
    return Camera(image),sym

def test(job):
    g,s=get(job)
    m=g.m
    choice=s['s_gfxp_values']+2
    calls=[]
    status=0
    def intercept(m,addr,size,data):
        calls.append((addr,m.reg_read(R0),m.reg_read(R0+1),bytes(m.mem_read(FB,N))))
        m.reg_write(R0,status)
        m.reg_write(PC,m.reg_read(LR))
    for addr in (DISPLAY,panel26.SUBMIT):
        m.hook_add(uc.UC_HOOK_CODE,intercept,begin=addr,end=addr)
    def submit():
        calls.clear()
        a=panel26.SITE
        require(g.call(a,0,0,end=a+4)==status,'stock submit status')
        require(len(calls)==1 and calls[0][:3]==(panel26.SUBMIT,0,0),'extra post or lost callback')
    def flush(route):
        m.mem_write(FB,NUMBERS)
        calls.clear()
        addr=CASES[route]
        require(g.call(addr,0,end=addr+4)==status,'display return')
        require(len(calls)==1 and calls[0][0]==DISPLAY and not g.get(s['wall_owner']),'display count/ownership')
        return calls[0][3]
    g.put(MODE,3)
    submit()
    require(not g.get(s['parameter26']),'normal draw latched')
    for mode in (1,2):
        g.call(s['gfxp_wall_resume'])
        g.put(MODE,3)
        g.put(choice,mode)
        g.word(s['gfxp_wall_ready'],0)
        m.mem_write(TEMP,b'GFXWALL1'+PHOTO)
        require(g.call(s['gfxp_wall_accept'],TEMP,N+8)==1,'wall load')
        out=PHOTO if mode==1 else bytes(b^255 for b in PHOTO)
        require(flush(1)==out and m.mem_read(FB,N)==NUMBERS,'live frame restoration')
        g.put(MODE,14)
        submit()
        require(g.get(s['parameter26'])==1,'shutdown producer not observed')
        require(flush(1)==out,'first frame after stock numbers')
        # Lose the live state after the first display. Simulate a subsequent
        # parameter redraw, including overwriting both working surfaces.
        g.word(s['gfxp_wall_ready'],0)
        g.put(choice,0)
        m.mem_write(s['gfxp_wall_file'],bytes(N+8))
        for path in (2,1,0,3):
            require(flush(path)==out and m.mem_read(FB,N)==out,'late display fallback')
        status=19
        submit()
        require(flush(1)==out and m.mem_read(FB,N)==NUMBERS,'failed transfer restore')
        status=0
        g.word(s['gfxp_wall_observe'],1)
        require(flush(1)!=out,'optional TAG')
        g.word(s['gfxp_wall_observe'],0)
        g.call(s['gfxp_wall_resume'])
        require(not g.get(s['parameter26']) and not g.get(s['saved26']),'OFF not cleared')
        require(flush(2)==NUMBERS,'stock mode')
    print('Live surface, stock producer, 4 closing routes, erased cache, invert, TAG, error and explicit OFF')
    print('PASS PANEL /',job.name)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--job',required=True)
    name=p.parse_args().job
    require(re.fullmatch(r'run-\d{8}-\d{6}-\d{6}',name),'job')
    test(WORK/name)
