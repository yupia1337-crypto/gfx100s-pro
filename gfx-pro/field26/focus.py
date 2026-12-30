"""Recompile the released AF5 RC4 tracker and predictors for the 2.13 face list."""
from resident import R34, HERE, NDK, require
import importlib.util, struct, subprocess, shutil

SITE=0x25b4c20
BASE=0xff0000
GATE=0xf1c002
COMPAT={0xf882a0:0xe34000ea, 0xf89170:0xe34070ea}

def u32(b,a):
    return struct.unpack_from('<I',b,a)[0]

def build(job):
    path=job/'af5'
    path.mkdir()
    for file in ('af5.c','af5.h','network_fast.inc','direct.h','network.inc','heat.inc','weights_v14.h'):
        shutil.copyfile(R34/'src/face_detection/af5'/file,path/file)
    for file in ('focus.c','focus.ld'):
        shutil.copyfile(HERE/file,path/file)
    args=[NDK/'clang.exe','--target=armv7-none-eabi','-mcpu=cortex-a7','-marm','-mfloat-abi=soft',
          '-Os','-fstack-usage','-ffreestanding','-fno-builtin','-fno-stack-protector',
          '-fno-unwind-tables','-nostdlib','-fuse-ld=lld','-Wl,-T,focus.ld','-Wl,-e,af26_list',
          'af5.c','focus.c','-o','focus.elf']
    subprocess.run(args,cwd=path,check=True)
    s=importlib.util.spec_from_file_location('af_elf',R34/'scripts/compile.py')
    reader=importlib.util.module_from_spec(s)
    s.loader.exec_module(reader)
    raw,segments,syms=reader.elf_image(path/'focus.elf')
    block=bytearray(65536)
    end=BASE
    for typ,off,addr,_,n,total,flags,_ in segments:
        require(typ==1 and BASE<=end<=addr and n<=total and addr+total<=BASE+len(block)
                and flags in (5,6) and off+n<=len(raw),'AF5 layout')
        block[addr-BASE:addr-BASE+n]=raw[off:off+n]
        end=addr+total
    symbols={k:syms[k] for k in ['af26_list','af5_reset','af5_step','af5_heat','af5_predict','af26_stats','state']}
    require(all(BASE<=v<BASE+len(block) for v in symbols.values()),'AF5 symbols')
    return block,symbols

def install(image,job):
    block,syms=build(job)
    require(not any(image[BASE:BASE+65536]) and not any(image[GATE-2:GATE+30]),'AF5 workspace')
    require(u32(image,SITE)==0xebffd697 and u32(image,0x25b4c18)==0xe30a04bc
            and u32(image,0x25b4c1c)==0xe34003ab,'2.13 stock face call site')
    require(u32(image,0x25a8e38)==0xebfffb03,'stock eye task')
    # Relocate the two readers of the Cinema compatibility byte away from
    # the PRO executable. In the released code, 0 selects enhanced retry.
    for a,expected in COMPAT.items():
        require(u32(image,a)==expected and u32(image,a-(4 if a==0xf882a0 else 8)) in
                (0xe30c0002,0xe30c7002),'AF SUPER BOOST gate')
        struct.pack_into('<I',image,a,(expected & ~255) | (GATE>>16))
    delta=syms['af26_list']-SITE-8
    require(delta%4==0 and -(1<<25)<=delta<(1<<25),'AF5 call out of range')
    image[BASE:BASE+65536]=block
    struct.pack_into('<I',image,SITE,0xeb000000 | ((delta//4)&0xffffff))
    return syms
