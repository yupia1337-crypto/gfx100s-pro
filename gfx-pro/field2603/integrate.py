"""GFX PRO 0.26.03: one 2.13 RAM image. No writes to removable drives."""
from resident import (require, BASE, HERE, R34, DAT, VENDOR, WORK, VERSION, new, make, PRO)
import layout, focus, pack, json, struct, shutil, sys
from focus import u32
sys.path.insert(0,str(VENDOR/'src'))
from gfx_sd.image import FirmwareImage
from gfx_sd.modules import FeatureModules
MODULES=('ra','fc','gfx100s-v9-og-dual-engine','gfx100s-v9-flog2c-iq',
         'gfx100s-v10-highrate-50-60p','gfx100s-v10-af-super-fusion')
ICON=(0x3bf3200,0x3bf504c,0x3bf538c,0x3bf55f4,0x3bf5d54,0x3fccbdc,0x3fccc64,0x3fd1c04,0x3fd1cf4)
FILM=('fs_settings','fs_mymenu','fs_fn_quick','fs_qmenu','conv_film')
EXPECTED=({'ui_icon_limit_%x'%a for a in ICON}|
          {'ui_'+n+t for n in ('measure_text','icon_width','icon_height','icon_kind','icon_desc') for t in ('','_target')}|
          {'menu_tbl_'+f+'_'+k for f in FILM for k in ('entries','props48')}|
          {'hwlut_get_ptr','natcolor_chroma'})
# Full reserved areas, including uninitialized memory and runtime allocations.
RESERVED={**layout.ZERO,**layout.LIVE,focus.BASE:65536,focus.GATE-2:32,0x890000:32768,
          0x89f700:0x900,0x89a000:0x5000}
IDENTITY=((0x129d2d8,36),(0x2357010,180))
def write_json(file,value):
    with file.open('x',encoding='utf8') as fp:json.dump(value,fp,ensure_ascii=False,indent=2)
def modules():
    return [(k,json.loads((VENDOR/'assets/modules'/(k+'.json')).read_text('utf8'))) for k in MODULES]
def spans(m):
    for a,o,n in m.get('records',[]):yield a,n
    for p in m.get('patches',[]):yield p['address'],len(p['data'])//2
def check_reserves(stock,source):
    occupied=sorted(RESERVED.items())
    for (a,n),(b,k) in zip(occupied,occupied[1:]):
        require(a+n<=b,'overlap of resident reserves')
    for a,n in occupied:
        require(not any(stock[a:a+n]) and not any(source[a:a+n]),f'occupied {a:x}')
    for name,m in modules():
        for a,n in spans(m):
            for start,length in [*occupied,*IDENTITY]:
                require(a+n<=start or start+length<=a, f'{name} at {a:x} vs {start:x}')

def vendor():
    cfg=json.loads((VENDOR/'configs/gfx100s-2.13.json').read_text('utf8'))
    require(cfg['model']=='GFX100S' and cfg['firmware']=='2.13','target')
    stock=FirmwareImage(DAT,cfg).ram()
    source,receipt=FeatureModules(VENDOR).apply(bytearray(stock),MODULES,config=cfg)
    require(receipt['enabled']==list(MODULES),'missing module')
    check_reserves(stock,source)
    return stock,source

def resolve(stock,source,job,meta):
    image=bytearray(source)
    regions=meta['regions']
    require(len(regions)==len(layout.LIVE) and {r['address'] for r in regions}==layout.LIVE.keys(),'region inventory')
    for r in regions:
        a=r['address']
        block=(job/'kit'/r['file']).read_bytes()
        require(len(block)==r['size'] and 0<len(block)<=layout.LIVE[a],r['file'])
        image[a:a+len(block)]=block
    words=meta['words']
    require(len(words)==len({w['address'] for w in words})==len({w['name'] for w in words}),'duplicate')
    require(meta['room']<=0x40000 and meta['scratch']<=0x20000 and meta['lut']==0x10000,'memory caps')
    overlap={w['name']:w['address'] for w in words if u32(source,w['address'])!=w['old']}
    require(set(overlap)==EXPECTED, 'unexpected registration overlap '+str(set(overlap)^EXPECTED))
    require(u32(source,0x2194d58)==0xeaf64d68 and u32(source,0x1f28300)==0xe5d0305a
            and u32(source,0x1f28380)==0xe92d4870,'RA chroma entry')
    # Replace both halves of each 8-byte icon redirect. The PRO cap is an
    # instruction, never the destination word of an indirect branch.
    for a in ICON:
        require(u32(image,a-4)==0xe51ff004 and 0x860000<=u32(image,a)<0x890000,'icon owner')
        image[a-4:a]=stock[a-4:a]
    require(u32(image,0x11d5dd0)==0xe51ff004 and u32(image,0x11d5dd4)==0x870100,'FC pointer')
    image[0x11d5dd4:0x11d5dd8]=stock[0x11d5dd4:0x11d5dd8]
    for w in words:
        a=w['address']
        require(u32(stock,a)==w['old'] and a%4==0 and all(a+4<=s or a>=s+n for s,n in RESERVED.items()),w['name'])
        struct.pack_into('<I',image,a,w['new'])
    syms=focus.install(image,job)
    import panel26
    for name,m in modules():
        for a,n in spans(m):
            require(a+n<=panel26.SITE or a>=panel26.SITE+4,'panel ownership '+name)
    panel=panel26.install(stock,image,job,words)
    # Compare all published video/AF spans to their final composed values, not
    # to intermediate overlapping patches. Only two AF gate references moved.
    for name,m in modules()[2:]:
        for a,n in spans(m):
            if source[a:a+n]!=image[a:a+n]:
                mod=bytearray(source[a:a+n])
                for at,v in focus.COMPAT.items():
                    if a<=at<a+n:struct.pack_into('<I',mod,at-a,(v&~255)|(focus.GATE>>16))
                require(mod==image[a:a+n],f'{name} drift at {a:x}')
    for a,n in IDENTITY:require(image[a:a+n]==stock[a:a+n],'identity drift')
    require(image[0x860000:0x890000]==source[0x860000:0x890000],'native film data')
    require(all(u32(image,w['address'])==w['new'] for w in words),'registration')
    require(image[0x899000:0x899400]==image[0x899400:0x899800],'control link leaked')
    for d in struct.unpack_from('<256I',image,0x899000):
        require((0x898000<=d<0x89a000 or 0x89f000<=d<0x89f700 or 0xda0000<=d<0xde0000
                 or layout.APP<=d<layout.APP+0x80000 or d==0) and not d%4,f'dispatch {d:x}')
    return image,dict(panel=panel,af5=syms,owners=overlap,modules=list(MODULES),registrations=len(words),
                      reserves=RESERVED,version=VERSION,application='single',hardware='PENDING')
def assemble(job,meta):
    stock,source=vendor()
    image,info=resolve(stock,source,job,meta)
    import gallery
    gallery.captions(image)
    card=job/'card'
    shutil.copytree(BASE/'card',card,ignore=shutil.ignore_patterns('FFBOOT.BIN','FFINIT.BIN'))
    (card/'GFXBOX').mkdir(exist_ok=True)
    for name in WALLS: shutil.copyfile(job/'field2603/art'/name,card/name)
    info['packed']=pack.emit(image,card)
    compare_assets(card)
    write_json(job/'integration.json',info)
    print('PASS packed readback',len(image),'bytes;',len(info['owners']),'film conflicts resolved')
    return image,info

WALLS=tuple(f'GFXW{i:02}.BIN' for i in range(7,16))
def compare_assets(card):
    files=lambda folder:{v.relative_to(folder) for v in folder.rglob('*') if v.is_file()}
    require((card/'GFXBOX').is_dir(),'missing journal directory')
    assets=files(BASE/'card')
    require(len(assets)==21 and files(card)==assets|set(map(type(card),WALLS)),'card inventory')
    for rel in assets-{type(card)('FFBOOT.BIN'),type(card)('FFINIT.BIN')}:
        require((card/rel).read_bytes()==(BASE/'card'/rel).read_bytes(),str(rel))
    for name in WALLS:
        data=(card/name).read_bytes()
        require(len(data)==8748 and data[:8]==b'GFXWALL1' and data==(HERE/'art'/name).read_bytes(),name)

def main():
    job=new()
    print('JOB',job.name,flush=True)
    archive=job/'field2603'
    archive.mkdir()
    for file in HERE.iterdir():
        if file.is_file() and file.suffix in {'.py','.c','.ld','.inc','.h'}:shutil.copyfile(file,archive/file.name)
    (archive/'art').mkdir()
    for name in WALLS:shutil.copyfile(HERE/'art'/name,archive/'art'/name)
    meta=make(job,('gallery',))
    assemble(job,meta)
    for file in archive.iterdir():
        if file.is_dir():continue
        require(file.read_bytes()==(HERE/file.name).read_bytes(),file.name+' changed during build')
    print('PASS BUILD /',job.name)
    return job
if __name__=='__main__':main()
