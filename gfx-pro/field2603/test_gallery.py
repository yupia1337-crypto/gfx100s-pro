"""Check final menu data, pref decoding, LCD file reads and native movie routes."""
import argparse, re, struct
from resident import BASE, PRO, WORK, require
from gallery import GALLERY
from test_panel import get

def test(job):
    prev,_=get(BASE)
    g,s=get(job)
    def txt(addr):
        return bytes(g.m.mem_read(addr,40)).split(b'\0')[0].decode('ascii')
    def check(parent,grp,options):
        require(g.get(parent+4)&65535==grp,'bad group')
        ent,props=g.get(parent+20),g.get(parent+24)
        for i,(short,long) in enumerate(options):
            require(g.get(ent+8*i)==i and g.get(ent+8*i+4)==0,'index')
            require((txt(g.get(props+i*48+4)),txt(g.get(props+i*48+8)))==(short,long),'caption '+str(i))
        require(g.get(ent+8*len(options))==0x7ffffffe and
                g.m.mem_read(props+48*len(options),48)==b'\xff'*48,'sentinel')
    tables=s['g_gfxp_tables']
    check(tables+256,0x81f,[('INFO','MOVIE > MODE'),('INFO','COL 1 ROW 5/6')])
    check(tables+3336,0x830,[(f'{i:02}',f'WALLPAPER {i:02}') for i in range(1,7)]+[(a,b) for a,b,_ in GALLERY])
    for address in (0x154f510,0x152c628):
        require(g.get(address+4)&65535==0x406,'MOVIE MODE')
        for off,n in [(20,7*8),(24,7*48)]:
            at=g.get(address+off)
            require(at==prev.get(address+off) and g.m.mem_read(at,n)==prev.m.mem_read(at,n),'native list drift')
        require([g.get(g.get(address+20)+8*k) for k in range(7)]==[*range(6),0x7ffffffe],'native OG unavailable')
    for i,addr in enumerate((0x40039e0,0x4003a04,0x4003a28,0x4003a48)):
        caption=('OG 4:3 '+('10b','12b')[i%2]+'\0').encode('utf-16-le')
        require(g.get((0x4003980 if i<2 else 0x40039b0)+12*(i%2))==addr,'caption link')
        require(g.m.mem_read(addr,len(caption))==caption,'OG text')
    for code in range(1,271):
        g.word(s['gfxp_wall_pref'],0)
        require(g.call(s['gfxp_wall_restore'],code)==1,'resume')
        v=code-1
        slot,motion=(v//3%6,v//18) if v<108 else (6+(v-108)//3%9,(v-108)//27)
        opt=s['s_gfxp_values']
        require((g.read(opt+2),g.read(opt+4),g.read(opt+5))==(v%3 or 128,slot,motion),'pref '+str(code))
    for bad in [0,271,0xffffffff]:
        g.word(s['gfxp_wall_pref'],0)
        require(g.call(s['gfxp_wall_restore'],bad)==0,'bad code')
    print('PASS guide, localized OG labels, 2 intact six-row selectors, 15 rows and 270 preference codes')

def worker(job):
    from test_box26 import machine, ROOT, page
    history=PRO/'history/field-0.26.02-20261230-213959/GFXBOX'
    cfg=PRO/'history/sd-F-02602-20261230-211350/previous/GFXCFG.BIN'
    card={ROOT+p.name:p.read_bytes() for p in history.glob('BB*.CSV')}
    require(len(card)==574,'field history')
    card['A:\\GFXCFG.BIN']=cfg.read_bytes()
    card['A:\\GFXWALL.BIN']=(cfg.parent/'GFXWALL.BIN').read_bytes()
    for n in range(7,16):
        file=f'GFXW{n:02}.BIN'
        card['A:\\'+file]=(job/'card'/file).read_bytes()
    with machine(job,card) as d:
        g=d.g
        g.on(g.sym['gfxp_wall_request'],lambda *_:0)
        d.idle()
        d.advance()
        require(d.creates[0]==page(575) and g.w32(g.sym['gfxp_wall_pref'])==2,'prior 574')
        for n in range(7,16):
            g.u8(g.sym['s_gfxp_values']+4,n-1)
            for _ in range(4):
                d.advance()
                if g.w32(g.sym['wall_code'])==((n-1)<<8)|1:break
            require(g.w32(g.sym['wall_code'])==((n-1)<<8)|1,'read '+str(n)+' '+str(d.opens[-5:]))
            require(g.get(g.sym['gfxp_wall_file'],8748)==card[f'A:\\GFXW{n:02}.BIN'],'payload '+str(n))
    print('PASS virtual card from 574 old BB pages, continued at 575, 9 actual file reads')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--job',required=True)
    name=p.parse_args().job
    require(re.fullmatch(r'run-\d{8}-\d{6}-\d{6}',name),'job')
    test(WORK/name)
    worker(WORK/name)
    print('PASS GALLERY /',name)

