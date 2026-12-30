"""Personal I.Q. text unit replay and optional checks on the assembled application."""
import argparse
from importlib import util
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

if not __debug__:
    raise RuntimeError("Assertions required")
PRO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRO))
from field25 import test_ui as old
from field26 import ui, video

BASE = PRO / "work/0.25.00/run-20261230-152159-882312"
NDK = PRO.parent / "firmware/tools/android-ndk-r27d/toolchains/llvm/prebuilt/windows-x86_64/bin"


def module(path):
    spec = util.spec_from_file_location("iq_page", path)
    m = util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def word(u, index, val):
    base = 0x8a0000
    a = base + index * 8
    n = index - 0x426
    rec, txt = base + 0xc000 + 12*n, base + 0xd000 + 32*n
    u.put(a+2, 1)
    u.put(a+4, rec, 4)
    u.put(rec, txt, 4)
    u.cpu.mem_write(txt, (val + "\0").encode("utf-16-le"))


def language(u, on, off):
    for i, val in enumerate((on, off, on, off)):
        word(u, 0x426+i, val)


def render(u, page, unit=False):
    pool, extra, table = (u.syms[k] for k in ("g_menu_str_pool", "g_ui25_menu", "g_gfxp_tables"))
    used = old.read(u.cpu, u.syms["g_menu_str_used"])
    raw = bytes(u.cpu.mem_read(pool, used))
    assert 0 < used <= 8448
    assert old.read(u.cpu, extra+952, 2) == len(page._ui25_names)
    assert old.read(u.cpu, table+1024+20) == extra
    assert [old.read(u.cpu, extra+8*i) for i in range(17)] == [*range(16), 0x7ffffffe]
    assert u.cpu.mem_read(extra+136+16*48,48) == b"\xff"*48
    targets = dict(old.ui.ZH, **ui.EXTRA)
    for k in ("OPEN GATE 4:3", "ADD 2880x2160"):
        del targets[k]
    targets.update({"MOVIE GUIDE":"录像指引", "MOVIE MODE > 4K":"摄像模式 > 4K",
                    "MOVIE MODE > OG":"摄像模式 > OG"})
    for level in ("LOW", "STD", "HIGH"):
        targets["RED HALO "+level] = targets.pop("HALATION "+level)
    assert page._ui25_names == targets
    pointers = {k: pool+raw.index(b"\0"+k.encode()+b"\0")+1 for k in targets}
    for i, (brief, label) in enumerate(old.ui.OPTIONS,12):
        for n, s in enumerate((brief,label),1):
            addr = old.read(u.cpu, extra+136+48*i+4*n)
            assert raw[addr-pool:].startswith(s.encode()+b"\0")
            pointers[s] = addr
    def text(key):
        return old.text_at(u, pointers[key])
    def choose(i):
        if unit:
            u.call("ui_fixture", (i-12)//2, i&1)
        else:
            old.setting(u,i)
    def touch():
        return u.call("gfx_pro_native_menus_get_touch_menu")
    assert touch() == 1
    assert text("BLOOM") == "BLOOM" and text("- MENU TOUCH ON") == "* MENU TOUCH ON"
    language(u, "ON", "OFF")
    assert text("BLOOM") == "BLOOM"
    language(u, "开", "关")
    for k, v in pointers.items():
        want = {"* ENGLISH":"- ENGLISH", "- ZH-CN":"* 简体中文",
                "* MENU TOUCH OFF":"- 菜单触控关","- MENU TOUCH ON":"* 菜单触控开"}.get(k,targets.get(k,k))
        assert text(k)==want,(k,text(k),want)
        if k in targets:
            out = u.t.REQ + 2048
            assert u.call("gfx_pro_hook_measure_text", v, out) == 1
            w,h = struct.unpack("<HH", u.cpu.mem_read(out,4))
            assert 0<w<=340 and h==48,(k,w,h)
    for key in (0x427,0x429):
        u.put(0x8a0000+key*8+4,0x8e0000-8,4)
    assert text("BLOOM") == "BLOOM"
    language(u," 启用","关闭")
    assert text("BLOOM") == "泛光"
    u.put(old.TP,0)
    assert touch() == 0 and text("* MENU TOUCH OFF") == "* 菜单触控关"
    u.put(old.TP,1)
    tmp = u.t.REQ + 1400
    u.cpu.mem_write(tmp,b"BLOOM\0")
    assert [ord(c) for c in old.text_at(u,tmp)] == [0xe100+ord(c) for c in "BLOOM"]
    auto, fx, diag = struct.unpack("<HHH",u.cpu.mem_read(table+5914,6))
    assert old.text_at(u,pool+diag-13) == "诊断 0.26.00"
    def sample(at, before, expected, length=15):
        assert len(before)<=length
        data=before.ljust(length).encode()+b"\0"
        pos=pool+at
        prev=bytes(u.cpu.mem_read(pos,len(data)))
        assert prev[-1] == 0
        u.cpu.mem_write(pos,data)
        actual=old.text_at(u,pos)
        assert actual==expected,(before,actual,expected)
        assert u.cpu.mem_read(pos,len(data))==data
        u.cpu.mem_write(pos,prev)
    for s, out in (("FX RENDERED","处理完成"),("FX CHECK ORDER","检查顺序"),
                   ("FX NO LIGHT","无高光"),("FX WAIT / PHOTO","等待拍摄")):
        sample(fx,s,out)
    sample(fx+16,"DATE 20261230 M","日期20261230手")
    sample(fx+32,"H3 B2 D1 LAST09","红3 泛2 日1 上次09")
    sample(fx+32,"H0 B0 DATE0 SET","红0 泛0 日0 设置")
    sample(fx+48,"WALL06  READY","壁纸06 就绪")
    sample(fx+48,"WALL03  TAG OFF","壁纸03 角标关")
    sample(fx+64,"LIVE FX ON 73","实时开 73")
    sample(fx+64,"R12345678 G11+","R12345678 G11+ ")
    sample(auto,"XMP AUTO -100","XMP 自动 -100",13)
    sample(diag+8,"LOOK / --- NONE","选择 / --- 无")
    sample(diag+104,"1ERR05   BERR04","首错05   日志错04")
    sample(diag+152,"T11H2V0 N00 G02","T11H2V0 N00 G02")
    sample(diag+175,"BB SAVE Q01 D00","黑匣已存 Q01 D00")
    sample(diag+191,"D 120 MS B 100%","等待120毫秒 B 100%")
    assert u.cpu.mem_read(pool,used)==raw
    if not unit:
        for row in (12,14):
            old.setting(u,row,old.touch.DOWN)
            old.setting(u,row,old.touch.BACK)
            old.setting(u,row,other=True)
            old.setting(u,row,opened=False)
        old.setting(u,16)
        assert touch() == 1 and text("BLOOM") == "泛光"
    choose(12)
    assert text("BLOOM") == "BLOOM" and text("* ENGLISH") == "* ENGLISH"
    choose(14)
    assert not touch() and text("* MENU TOUCH OFF") == "* MENU TOUCH OFF"
    language(u,"ON","OFF")
    choose(13)
    assert text("BLOOM") == "泛光"
    choose(15)
    assert touch() and text("- MENU TOUCH ON") == "* 菜单触控开"
    assert u.cpu.mem_read(pool,used)==raw
    print(f"EN/ZH {len(targets)}, stock language, manual, report, DIAG, codes, touch, text guards")


def local(tmp):
    # Compile only the personal text and measurement functions, no camera build.
    t = old.touch.prior.harness(BASE)
    from packer.menu_builder import _intern_str_pool, MENU_ARENA_BASE as base
    parent = BASE / "src"
    for f in ui.TARGETS[:-1]:
        data = (parent/f).read_text("utf8")
        if f.endswith("gfxp_page.py"):
            data=video.page(data)
        (tmp/f).parent.mkdir(parents=True,exist_ok=True)
        (tmp/f).write_text(data.replace("DIAG 0.25.00","DIAG 0.26.00"),"utf8")
    ui.apply(tmp)
    try:
        ui.apply(tmp)
    except ValueError as exc:
        assert "Already contains" in str(exc)
    else:
        raise AssertionError("Repeated install")
    page = module(tmp/"packer/gfxp_page.py")
    src = tmp/"payload/src"
    with (src/"pro_native_menus.c").open("a",encoding="utf8") as fp:
        fp.write("\nvoid ui_fixture(unsigned i,unsigned v){ui25_settings[i]=v;}\n")
    from features import SOURCE_DEFINES as flags
    args = [NDK/"clang.exe","--target=armv7-none-eabi","-mcpu=cortex-a7","-mfpu=vfpv4-d16",
            "-mfloat-abi=softfp","-marm","-Oz","-ffreestanding","-fno-builtin",
            "-I"+str(src),"-I"+str(parent/"payload/src"),"-I"+str(BASE/"kit/_build"),
            "-DPRO_ROOM=1","-DPRO_UI_FONT_WIDTHS=1","-DPRO_CARD_FILES=1",
            "-ffunction-sections","-fdata-sections"]
    for n in ("pro_native_menus.c","pro_ui_font_icons.c","pro_display_touch_60hz.c"):
        subprocess.run([*args,*flags.get(n,()),"-c",src/n,"-o",tmp/(n+".o")],check=True)
    subprocess.run([NDK/"ld.lld.exe","--gc-sections","--entry=gfx_pro_hook_ascii_to_u16",
                    "-u","gfx_pro_hook_measure_text","-u","ui_fixture","-u","gfx_pro_native_menus_get_touch_menu",
                    f"--section-start=.pro_menu_tables={base:#x}","-o",tmp/"lang.elf",
                    tmp/"pro_native_menus.c.o",tmp/"pro_ui_font_icons.c.o"],check=True)
    im=t.Elf32Image(tmp/"lang.elf")
    u=object.__new__(old.touch.prior.UI)
    u.t,u.syms=t,im.syms
    cpu=u.cpu=t.Uc(t.UC_ARCH_ARM,t.UC_MODE_ARM)
    cpu.mem_map(0,0x8000000)
    for a,end,pos in im._alloc:
        cpu.mem_write(a,im.raw[pos:pos+end-a])
    u.put(old.TP,1)
    # Feed the existing six + 39 custom list back to the page builder.
    e=t.Elf32Image(BASE/"kit/_build/gfx100s_pro_slot_a.elf")
    b=(BASE/"card/FFBOOT.BIN").read_bytes()
    at=b.index(struct.pack("<4HII",93,0,0x80d,0,8,0))
    start=at-e.syms["g_gfxp_tables"]+base
    arena=bytearray(b[start:start+0x20000])
    pool=e.syms["g_menu_str_pool"]
    used=[struct.unpack_from("<I",arena,e.syms["g_menu_str_used"]-base)[0]]
    strings=bytearray(arena[pool-base:pool-base+8448])
    # Replace the version at its original fixed-width position.
    assert strings.count(b"DIAG 0.25.00")==1
    strings=strings.replace(b"DIAG 0.25.00",b"DIAG 0.26.00")
    def write(addr, data):
        assert base<=addr<=base+len(arena)-len(data)
        arena[addr-base:addr-base+len(data)]=data
    assert page.install(("video","lut","hdf","shoulder","touch"),e,page.IQ,
           e.syms["g_child_tables"]+4*32,arena,base,lambda k:_intern_str_pool(strings,used,pool,k),
           write,lambda a,i,p:write(a,struct.pack("<II",i,p)),
           lambda a,r:write(a,struct.pack("<12I",*r)),e.syms["g_parent_entries"],
           e.syms["g_parent_props"],True,"HDF (CLARITY -1)",None,"WALLPAPER",True)==16
    for key in ("g_ui25_menu","g_gfxp_tables"):
        off=e.syms[key]-base
        data=arena[off:off+e.sym_sizes[key]]
        # Rebase only the links used by the isolated text functions.
        if key=="g_ui25_menu":
            for i in range(12,16):
                for col in (4,8):
                    n=136+48*i+col
                    p,=struct.unpack_from("<I",data,n)
                    struct.pack_into("<I",data,n,p-pool+im.syms["g_menu_str_pool"])
        else:
            struct.pack_into("<I",data,1044,im.syms["g_ui25_menu"])
        cpu.mem_write(im.syms[key],bytes(data))
    cpu.mem_write(im.syms["g_menu_str_pool"],bytes(strings))
    u.put(im.syms["g_menu_str_used"],used[0],4)
    render(u,page,True)
    print("PASS UI / source")


def candidate(name):
    assert re.fullmatch(r"run-\d{8}-\d{6}-\d{6}",name)
    job=PRO/"work/0.26.00"/name
    assert job.resolve(strict=True)==job
    t=old.touch.prior.harness(job)
    e=t.Elf32Image(job/"kit/_build/gfx100s_pro_slot_a.elf")
    page=module(job/"src/packer/gfxp_page.py")
    meta=json.loads((job/"kit/resident.json").read_text("utf8"))
    for site in ("tp_menu_gate","touch_ui_recv","ui_ascii_glyphs","ui_measure_text","ui_text_scale"):
        assert sum(row["name"]==site for row in meta["words"])==1,site
    pool=e.syms["g_menu_str_pool"]
    row,=[r for r in meta["regions"] if r["address"]<=pool<r["address"]+r["size"]]
    data=(job/"kit"/row["file"]).read_bytes()
    def part(k):
        start=e.syms[k]-row["address"]
        size=e.sym_sizes[k]
        assert 0<=start<=len(data)-size
        return data[start:start+size]
    rows=part("g_gfxp_tables")
    diag,=struct.unpack_from("<H",rows,5918)
    assert part("g_menu_str_pool")[diag-13:diag]==b"DIAG 0.26.00\0"
    def make():
        u=old.touch.Panel(t,e,(rows,part("g_menu_str_pool"),diag))
        u.cpu.mem_write(row["address"],data)
        assert u.call("gfxp_touch_mode")==0
        return u
    u=make()
    table=e.syms["g_child_tables"]+4*32
    a,b=old.read(u.cpu,table+20),old.read(u.cpu,table+24)
    for i in range(1,40):
        n,=[p for p in range(67) if old.read(u.cpu,a+8*p)==12+i]
        ptr=old.read(u.cpu,b+n*48+8)
        assert pool<=ptr<pool+8448
        assert old.text_at(u,ptr).startswith(f"Y{i:02} ")
    render(u,page)
    old.panel_work(make())
    assert old.contact(make())==(old.touch.OK,0)
    def disabled():
        u=make()
        old.setting(u,14)
        return u
    old.test_contacts(disabled)
    # Exercise the earlier live-view TAP and deferred AF cases too, now with
    # the independent menu-touch preference defaulting to on.
    prior=old.touch.prior
    for suite in (prior.original, prior.late_box, prior.rejected, prior.unsafe_sequences,
                  old.touch.competing_keys):
        suite(t,e)
    for suite in (old.touch.menu_path,old.touch.media,old.touch.menu_contact):
        suite(t,e,(rows,part("g_menu_str_pool"),diag))
    print("Resident I.Q., Y01..39, tap, drag, EVF, delayed events, TEST, PREVIEW/DIAG 0/14")
    print("Touch regression: OK/BACK, late AF, competing keys, media, stale TAP, TEST and SHOT")
    print("PASS UI /",name)


if __name__=="__main__":
    parser=argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--job")
    opts=parser.parse_args()
    if opts.job:
        candidate(opts.job)
    else:
        with TemporaryDirectory(prefix="ui26_") as folder:
            local(Path(folder))
