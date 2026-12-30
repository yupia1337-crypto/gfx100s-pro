"""Read final 2.13 menu rows and exercise the active resident in ARM."""
import argparse, re
from resident import BASE, WORK, require
from test_panel import get

def choices(camera,s):
    tbl=s['g_child_tables']+4*32
    require(camera.get(tbl+4)&65535==0x7d9,'CUSTOM group')
    ent,prop=camera.get(tbl+20),camera.get(tbl+24)
    def title(x):
        if x<4096: return x
        return bytes(camera.m.mem_read(x,48)).split(b'\0')[0]
    rows=[]
    for n in range(80):
        v=camera.get(ent+8*n)
        if v==0x7ffffffe:
            require(camera.m.mem_read(prop+48*n,48)==b'\xff'*48,'props end')
            return rows
        rows.append((v,title(camera.get(prop+48*n+4)),title(camera.get(prop+48*n+8))))
    raise ValueError('CUSTOM terminator')

def test(job):
    before=choices(*get(BASE.parent.parent/'0.26.01/run-20261230-165143-583560'))
    g,s=get(job)
    after=choices(g,s)
    require(after==choices(*get(BASE)), '0.26.02 menu drift')
    sky=[r for r in before if r[2]==b'Y25 SKY BLOCKS']
    require(len(sky)==1 and sky[0][0]==37,'expected original Y25')
    expected=[(13 if v==37 else v,k,t) for v,k,t in before if not 13<=v<=51 or v==37]
    skyrow=expected.pop(9)
    require(skyrow==(13,b'Y25',b'Y25 SKY BLOCKS') and [v for v,k,t in expected[9:12]]==[145,146,147],'three retained film shortcuts')
    expected.insert(12,skyrow)
    require(len(before)-len(after)==38 and after==expected,'CUSTOM rows, shortcuts, order or labels')
    require([a.name for a in (job/'card/LUTS').glob('Y??.CUB')]==['Y25.CUB'],'personal LUT set')
    require((job/'card/LUTS/Y25.CUB').read_bytes()==(BASE/'card/LUTS/Y25.CUB').read_bytes(),'Y25 changed')
    addr=g.get(s['pro_named_path.paths']+9*4)
    require(bytes(g.m.mem_read(addr,13))==b'LUTS\\Y25.CUB\0','resident SD path')
    state=s['g_pro_menu_state']
    g.word(state,0x47465839)
    for v,key,xmp in [(13,13,-9),(14,100,0),(37,100,0),(51,100,0),(5,5,0),(0,0,0)]:
        g.put(state+20+4,v)
        require(g.call(s['gfxp_diag_look'],0)==key,'published look '+str(v))
        require(g.call(s['gfxp_xmp_dehaze'])==xmp & 0xffffffff,'XMP value '+str(v))
    g.call(s['gfxp_bb_menu'],0x7d9,13,8)
    require(g.get(s['bb_queue']+12)==0x7d925,'journal must keep Y25, not Y01')
    print('CUSTOM 38 rows removed, Y25 SKY BLOCKS retained, linked dehaze -9, original table and all shortcuts preserved')
    print('PASS SKY /',job.name)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--job',required=True)
    job=p.parse_args().job
    require(re.fullmatch(r'run-\d{8}-\d{6}-\d{6}',job),'job')
    test(WORK/job)
