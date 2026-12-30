"""0.26.00 isolated PRO still-menu and LUT dispatcher tests. No camera input."""
import ctypes
import _ctypes
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent

if not __debug__:
    raise RuntimeError("Assertions required")
PRO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRO))
from field26 import film

BASE = PRO / "work/0.25.00/run-20261230-152159-882312/src"
VENDOR = PRO / "field25/cinema/vendor/gfx100s"
NDK = PRO.parent / "firmware/tools/android-ndk-r27d/toolchains/llvm/prebuilt/windows-x86_64/bin"


def menu_samples():
    # Public RA / FC data applied to blank memory only. No stock image is read.
    sys.path.insert(0, str(VENDOR / "src"))
    from gfx_sd.modules import FeatureModules
    data, _ = FeatureModules(VENDOR).apply(bytearray(0x4690000), ["ra", "fc"],
                                          config={"model": "GFX100S", "firmware": "2.13"})
    for p, header in [(13, 0x153a8c8), (14, 0x153a8e8), (15, 0x150f970),
                      (16, 0x152a138), (58, 0x1522c10)]:
        ent, props = struct.unpack_from("<II", data, header + 20)
        assert ent and props
        rows = [struct.unpack_from("<I", data, ent + i*8)[0] for i in range(22)]
        rows = rows[:rows.index(0x7ffffffe)]
        assert rows[10:12] == ([19, 20] if p == 58 else [2, 4])
        for i in (10, 11):
            w = struct.unpack_from("<12I", data, props + 48*i)
            if p == 16:
                assert w[4] == (0xff002001, 0xff002009)[i-10]
            elif p == 58:
                assert w[3] == (0x2005, 0x200c)[i-10]
            else:
                assert w[2:4] == ((0x2000, 0x2001), (0x2007, 0x2008))[i-10]
        yield p, rows


def check_menus(source):
    a = source.index("            if p_idx == PARENT_CONV_FILM or ")
    b = source.index("            elif p_idx in (PARENT_FACE_EYE,", a)
    patch = compile(dedent(source[a:b]), "menu_builder.py:film", "exec")

    def build(p, values, cap, cube=True):
        out, props = dict(enumerate(values)), {}
        env = dict(p_idx=p, ram=struct.pack("<I", 0x82e) + b"".join(
            struct.pack("<II", v, 0) for v in values), r_prp=0, r_ent=4,
            exp_dgrp=0x6a5 if p == 58 else 0x454 if p >= 53 else 0x451,
            exp_kind=2 if p in (16, 57) else 3, PRO_FSIM_VAL_BASE=32,
            PRO_FSIM_VAL_COUNT=6, n=len(values), stock_n=len(values), pool_cap=cap,
            has_cube=cube, PARENT_FS_SETTINGS=13, PARENT_MOV_FS_SETTINGS=53,
            PARENT_CONV_FILM=58, dst_ent_va=0, dst_prp_va=0, struct=struct,
            header_msg_id=702, intern=lambda x: x,
            k_fsim_opts=[(10+k, 20+k, 30+k, 40+k, 50+k) for k in range(6)],
            write_entry=lambda addr, v, _: out.update({addr//8: v}),
            write_props=lambda addr, w: props.update({addr//48: w}))
        exec(patch, env)
        result = [out[i] for i in range(env["n"])]
        assert len(result) < cap and len(set(result)) == len(result)
        return result, props

    for p, merged in menu_samples():
        native = (19, 20) if p == 58 else (2, 4)
        stock = [v for v in merged if v not in native]
        extras = [36, 37] if p == 58 else [34, 35, 36, 37]
        cap = 24 if p == 58 else 26 if p == 16 else 20
        for rows in (stock, merged):
            items, props = build(p, rows, cap)
            assert items[:len(rows)] == rows and items[-len(extras):] == extras
            assert set(items) == set(merged + extras)
            assert not set(items) & {32, 33}
            for k, v in enumerate(native):
                w = props[items.index(v)]
                assert w[4 if p == 16 else 3 if p == 58 else 2] == (50 if p == 16 else 10) + k
            none, _ = build(p, rows, cap, False)
            assert none == [v for v in items if v != 35]
        for bad, limit in ((stock+[native[0]], cap), (merged+[native[1]], cap),
                           (stock+[32], cap), (stock, cap-1)):
            try:
                build(p, bad, limit)
            except ValueError:
                continue
            raise AssertionError((p, bad, limit))
        if p != 58:
            assert merged[3] == 14 and merged[8] == 17
            movie = 57 if p == 16 else 53
            assert build(movie, stock, cap-2)[0] == stock + [32, 33, 34, 35]
    print("PASS R34 I.Q./My Menu/Fn/Q 2,4 / RAW 19,20 / plain and merged / movie / limits")


def section(src, start, stop):
    a = src.index(start)
    return src[a:src.index(stop, a)]


def host(tmp, lut, menus):
    # Compile the actual selectors. Stub only the surrounding UI, storage and stock calls.
    source = r'''
typedef unsigned uint32_t;
typedef unsigned short uint16_t;
typedef unsigned char uint8_t;
typedef __UINTPTR_TYPE__ uintptr_t;
#define PRO_HWLUT_STOCK_LUT_COUNT 4u
#define PRO_HWLUT_STOCK_LUT_BASE 0x017f1c8cu
#define PRO_FSIM_USER_CUBE_MODE 4u
#define PRO_FSIM_SM_IDX(x) 0
#define PRO_FSIM_SM_STATE(x) 1
#define PRO_FSIM_SM_MODE(x) (x)
#define gfxp_bb_note(...) ((void)0)
#define gfxp_look_sample(...) ((void)0)
#define gfxp_look_serial() 0
#define stock_log_picture(ctx,live) 0
#define photo_lut_mode(ctx,live) mode26
#define pro_natcolor_convert_lut(ctx) raw26
#define pro_natcolor_converted(ctx) 5
#define live_prepare_lut(mode,ctx) 1
static unsigned mode26,raw26,display26,stock26,reads;
static struct {unsigned get_count_hits,get_ptr_hits,last_mode,route_hits,last_ptr,last_lut_idx;} g_pro_hwlut_stats;
static unsigned g_fsim_pro_state_mode;
static uint16_t *g_fsim_pro_lut_buf[2];
static unsigned live_read_custom_lut_mode(void){return display26;}
static unsigned live_read_open_log_mode(void){return 0;}
static unsigned live_lut_mode(unsigned m){return mode26;}
static void *pro_natcolor_convert_ptr(void){return raw26 ? (void*)0x700 : 0;}
static const uint16_t *gp_read_cube(unsigned *s){++reads;*s=4;return (void*)0x500;}
static void live_call_stock_fsim_to_lut(const void *ctx, unsigned live,uint8_t *b,uint8_t *id){
    *b=0; *id=stock26;
}
''' + section(lut, "#define GP_FC_ID ", "static const uint16_t *gp_read_cube(")
    source += section(lut, "uint32_t gfx_pro_hwlut_live_get_ptr(", "static uint32_t live_build_lut(")
    source += section(lut, "void gfx_pro_hwlut_live_film_sim_to_lut(", "\n/* ===")
    source += r'''
__declspec(dllexport) unsigned route(unsigned stock,unsigned mode,unsigned monitor,unsigned raw,unsigned live){
    mode26=mode; display26=monitor; raw26=raw; stock26=stock; reads=0;
    uint8_t id=255,b=1;
    void *out=0;
    gfx_pro_hwlut_live_film_sim_to_lut(0,live,&b,&id);
    if(b || id>=gfx_pro_hwlut_live_get_count() || !gfx_pro_hwlut_live_get_ptr(&out,id)) return 0;
    if(reads!=(id==5 || id==6)) return 0;
    return (unsigned)(uintptr_t)out;
}
__declspec(dllexport) unsigned lookup(unsigned id, unsigned mode) {
    void *out=0; mode26=mode; display26=raw26=0;
    return gfx_pro_hwlut_live_get_ptr(&out,id)?(unsigned)(uintptr_t)out:0;
}
#define PRO_FSIM_VAL_BASE 32u
#define PRO_MENU_CUSTOM_3D_LUT 4u
#define PRO_DGRP_BASE 0x7d5u
#define FUJI_DGRP_MOV_FILM_SIM 0x454u
#define FUJI_DGRP_FILM_SIM 0x451u
#define PRO_NO_MENU 0
#define pro_card_applying() 0
#define s_opening 0
#define menu_option_available(a,b) 1
#define blocked_by(a,b) 0
#define movie_active() 0
#define unsupported_row(a,b) 0
#define film_row_off(a,b) 0
#define movie_choice_blocked(a,b,c) 0
#define is_film_sim_group(v) ((v)==0x451 || (v)==0x454)
''' + section(menus, "#define GP_FILM_ACTION ", "static const ProExtraChoice")
    source += "__declspec(dllexport) unsigned menu(unsigned disp_grp, unsigned item_val){\n"
    source += section(menus, "    uint32_t shortcut = disp_grp", "    gate_row_commit(disp_grp, item_val);")
    source += "return (disp_grp<<16)|item_val;}\n"
    source += r'''
#define PRO_FSIM_VAL_LAST 37u
#define PRO_FSIM_VAL_USER_CUBE_LUT 35u
#define FUJI_FSIM_STOCK_VAL_MAX 23u
#define PRO_CARD_LUT 0
#define PRO_CARD_LOG 1
#define gfxp_bb_replacing() ((void)0)
#define leave_log() ((void)0)
#define pro_menu_dmb_sy() ((void)0)
#define gfx_pro_guard_record_fault(...) ((void)0)
#define card_lut(group,v) 0
#define PRO_FSIM_LAST_BASE_PTR (&last)
static uint8_t last;
static unsigned dropped;
static void pro_card_drop(unsigned i){dropped |= 1u<<i;}
static struct { uint8_t pro_film_sim_mode, values[64]; unsigned commit_count; } g_pro_menu_state;
''' + section(menus, "static void drop_looks(void) {", "\n#if defined(__arm__)")
    source += r'''
__declspec(dllexport) unsigned native(unsigned item_val, unsigned slot) {
    unsigned handled=1;
    dropped=0;
    g_pro_menu_state.values[PRO_MENU_CUSTOM_3D_LUT]=slot;
    g_pro_menu_state.pro_film_sim_mode=35;
''' + section(menus, "        drop_looks();\n        if (item_val == PRO_FSIM_VAL_USER_CUBE_LUT",
              "\n    } else if (disp_grp == FUJI_DGRP_FILM_SIM_ACROS")
    source += r'''
    return !handled && dropped==3 && !g_pro_menu_state.pro_film_sim_mode &&
           !g_pro_menu_state.values[PRO_MENU_CUSTOM_3D_LUT];
}
'''
    (tmp/"h.c").write_text(source, "utf8")
    run(tmp, "clang.exe", "--target=x86_64-pc-windows-msvc", "-ffreestanding",
        "-fno-builtin", "-fno-stack-protector", "-Oz", "-c", "h.c", "-o", "h.obj")
    run(tmp, "ld.lld.exe", "-flavor", "link", "/dll", "/nodefaultlib", "/noentry", "/out:h.dll", "h.obj")
    dll = ctypes.CDLL(str(tmp/"h.dll"))
    try:
        for live in (0, 1):
            for stock in (3, 4, 3, 4):
                assert dll.route(stock, 0, 0, 0, live) == (0x1809c8c if stock == 3 else 0x871000)
                assert dll.route(stock, 4, 0, 0, live) == 0x500
                assert dll.route(stock, 4, 1, 0, live) == 0x500
                assert dll.route(stock, 4, 0, 1, live) == 0x700
        for mode in (0, 4):
            assert dll.lookup(4,mode) == film.FC_TABLE
            assert dll.lookup(5,mode) == (0x500 if mode else 0)
            for v in (6, 7, 8, 255):
                assert not dll.lookup(v,mode)
        for v in (2, 4, 14, 17, 0, 5):
            assert dll.menu(0x451, v) == 0x4510000+v
            for slot in (0, 1, 2, 10, 11, 12, 13, 51):
                assert dll.native(v, slot) == 1
        for v in (32, 33):
            assert dll.menu(0x451, v) == 1
        assert dll.menu(0x451,34) == 0x7d9000c
        for k in range(3):
            assert dll.menu(0x454, 32+k) == dll.menu(0x7d9, 145+k) == 0x7d9000a+k
        for v in range(13, 52):
            assert dll.menu(0x7d9, v) == 0x7d90000+v
    finally:
        _ctypes.FreeLibrary(dll._handle)
    print("PASS C menu dispatch / W+ / 39 CUSTOM / SD shortcuts / native 3,4 / personal 5 / display 6 / RAW 7")


def run(tmp, exe, *args):
    subprocess.run([NDK/exe, *args], cwd=tmp, check=True,
                   env=dict(os.environ, TEMP=str(tmp), TMP=str(tmp)))


def main():
    with TemporaryDirectory(prefix="pro26_film_") as tmp:
        tmp = Path(tmp)
        src = tmp/"payload/src"
        src.mkdir(parents=True)
        for path in (BASE/"payload/src").iterdir():
            if path.suffix in (".c", ".inc", ".h"):
                shutil.copyfile(path, src/path.name)
        (tmp/"packer").mkdir()
        shutil.copyfile(BASE/film.TARGETS[0], tmp/film.TARGETS[0])
        film.apply(tmp)
        check_menus((tmp/film.TARGETS[0]).read_text("utf8"))
        host(tmp, (src/"pro_hw_lut_rawconv.c").read_text("utf8"), (src/"pro_native_menus.c").read_text("utf8"))
        for module in ("pro_native_menus", "pro_hw_lut_rawconv"):
            run(tmp, "clang.exe", "--target=armv7-none-eabi", "-mcpu=cortex-a7", "-mfpu=vfpv4-d16",
                "-mfloat-abi=softfp", "-marm", "-Os", "-ffreestanding", "-fno-builtin",
                "-fno-stack-protector", "-DPRO_ROOM=1", "-DPRO_CARD_FILES=1",
                "-DPRO_HWLUT_ENABLE_LIVE_HOOKS=1", "-I", src, "-c", src/(module+".c"), "-o", module+".o")
        print("PASS ARM objects / 0.26.00 film")


if __name__ == "__main__":
    main()
