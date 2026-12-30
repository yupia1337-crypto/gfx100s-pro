"""Isolated video integration tests. No camera or firmware image input.
SPDX-License-Identifier: GPL-2.0-only
"""
from pathlib import Path
import argparse
import ctypes
import json
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PRO = HERE.parent
SRC = PRO / "work/0.25.00/run-20261230-152159-882312/src"
VENDOR = PRO / "field25/cinema/vendor/gfx100s"
TOOLS = PRO.parent / "firmware/tools"
sys.path[:0] = [str(HERE), str(TOOLS / "python"), str(VENDOR / "src")]
import video
from gfx_sd.modules import FeatureModules


def ranges():
    # Validate module order with the vendor's own composition routine on
    # synthetic declared input. No stock data or program execution.
    modules = [json.loads((VENDOR / "assets/modules" / (key+".json")).read_text("utf8"))
               for key in video.MODULES]
    assert [m["requires"] for m in modules] == [[], [video.MODULES[0]]]
    assert [len(m["patches"]) for m in modules] == [138, 125]
    spans = [[(p["address"], p["address"] + len(p["data"])//2) for p in m["patches"]]
             for m in modules]
    assert sum(a < d and c < b for a,b in spans[0] for c,d in spans[1]) == 3
    assert sum(0xe80000 <= a < 0xe90000 for a,b in spans[1]) == 20
    image = bytearray(max(b for entries in spans for a,b in entries))
    for m in reversed(modules):
        for p in reversed(m["patches"]):
            start = p["address"]
            declared = bytes.fromhex(p["old"])
            image[start:start+len(declared)] = declared
    config = {"model": "GFX100S", "firmware": "2.13"}
    api = FeatureModules(VENDOR)
    try:
        api.apply(image, video.MODULES[::-1], config=config)
    except ValueError:
        pass
    else:
        raise AssertionError("dependency order")
    try:
        _, summary = api.apply(image, video.MODULES, config=config)
    except ValueError:
        raise AssertionError("module composition rejected") from None
    assert summary["enabled"] == list(video.MODULES)
    print("PASS released OG + highrate declarations, 138 + 125 entries, 3 ordered overlaps, reverse order rejected")
    return spans[0] + spans[1]


def disjoint(spans, resources):
    for start, size in resources:
        assert size > 0
        assert not any(start < b and a < start + size for a,b in spans), "Cinema overlap"


def compile_menu(root, f, enabled):
    name = "pro_native_menus.c"
    flags = [f["GROUP_DEFINES"][g][name] for g in enabled
             if name in f["GROUP_DEFINES"].get(g, {})]
    flags.extend(f["SOURCE_DEFINES"][name])
    clang = TOOLS / "android-ndk-r27d/toolchains/llvm/prebuilt/windows-x86_64/bin/clang.exe"
    src = root / "payload/src"
    subprocess.run([clang, "--target=armv7-none-eabi", "-mcpu=cortex-a7", "-mfpu=vfpv4-d16",
                    "-mfloat-abi=softfp", "-marm", "-ffreestanding", "-fno-builtin",
                    "-ffunction-sections", "-fdata-sections", *flags, "-I"+str(src),
                    "-c", src/name, "-o", root/"menu.o"], check=True)


def replay(root):
    # Extract the actual new C decision and the old value guard. No original
    # camera service is executed. The direct return is passed to the native UI.
    native = "payload/src/pro_native_menus.c"
    after = (root/native).read_text("utf8")
    before = (SRC/native).read_text("utf8")
    old = before.split("} else if (item_val > FUJI_MOV_PIX_STOCK_VAL_MAX) {",1)[1].split("} else {",1)[0]
    new = after.split("/* Cinema 0x406 sizes",1)[1].split("*/",1)[1].split("} else if (disp_grp == FUJI_DGRP_MOVIE_BITRATE)",1)[0]
    assert "gfx_pro_guard_record_fault" in old and "gfx_pro_guard_record_fault" in new
    assert "gate_row_commit(disp_grp, item_val);" not in after
    for name in ("pred", "get", "gate"):
        body = after.split("uint32_t gfx_pro_hook_menu_"+name+"(", 1)[1].split("\n}", 1)[0]
        assert "card_check();" in body
        assert "if ((disp_grp == FUJI_DGRP_MOVIE_PIXEL || disp_grp == FUJI_DGRP_MOVIE_FPS)" in body
    code = r"""
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
static unsigned errors;
#define gfx_pro_guard_record_fault(code,val,grp) (++errors)
static unsigned check(unsigned item_val, int previous) {
    unsigned handled=0;
    if (previous) {
        if (item_val>3u) { """ + old + """
        }
    } else { """ + new + """
    }
    return handled;
}
int main(void) {
    assert(check(4,1)==1 && check(5,1)==1 && errors==2);
    for (unsigned i=0;i<=5;i++) assert(check(i,0)==0);
    assert(errors==2);
    for (unsigned i=6;i<256;i++) assert(check(i,0)==1);
    assert(check(UINT32_MAX,0)==1 && errors==253);
    puts("PASS former size guard rejects OG 4/5, new native 0..5 continuation and 251 invalid values blocked");
}
"""
    compile_run = runpy.run_path(str(PRO / "field15/video_check.py"))["compile_run"]
    previous = tempfile.tempdir
    try:
        tempfile.tempdir = str(root)
        compile_run(code)
    finally:
        tempfile.tempdir = previous


def test_source(root, spans):
    shutil.copytree(SRC/"payload/src", root/"payload/src")
    for name in ("features.py", "packer/menu_builder.py", "packer/gfxp_page.py"):
        (root/name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(SRC/name, root/name)
    if (HERE/"ui.py").is_file():
        runpy.run_path(str(HERE/"ui.py"))["apply"](root)
    video.apply(root)
    f = runpy.run_path(str(root/"features.py"))
    m = runpy.run_path(str(root/"packer/menu_builder.py"))
    page = runpy.run_path(str(root/"packer/gfxp_page.py"))
    enabled = f["resolve_features"](raw_features=["menus,hwlut,card_files,gfxp_hdf,gfxp_capture"])
    args = [f[k] for k in ("OS_SOURCES","EXPORTED_SYMS","SHARED_STATE_SYMS","IMMUTABLE_SYMS",
                           "AAPCS_SYM_ORDER","ZCLOB_SYM_ORDER")]
    selected = f["without_left_out"](enabled,*args)
    assert not any("pro_gate_" in name for seq in selected for name in seq)
    assert all(len(args[i])==len(selected[i]) for i in (4,5))
    for feature in video.REMOVE_FEATURES:
        try:
            f["without_left_out"]([*enabled,feature],*args)
        except ValueError:
            continue
        raise AssertionError(feature)
    hooks = [h for h in f["HOOK_SPECS"] if f["hook_allowed_for_features"](h, enabled)]
    assert not any(h.name.startswith(("play_43_", "gate_", "movie_size_line")) for h in hooks)
    assert m["check_menu_wiring"](enabled, {h.name for h in hooks}) == 1
    _, stock = m["menu_policy"](enabled)
    assert all(m["PARENT_MOV_" + k + tail] in stock for k in ("PIXEL","FPS","BITRATE") for tail in ("","_Q"))
    assert page["ROWS"][3][0]=="MOVIE GUIDE" and len(page["ROWS"][3][1])==2
    assert "2880" not in str(page["ROWS"])
    zh = page["_ui25_names"]
    assert len(zh)<=160 and 1+len(zh)*2+sum(2+len(x) for x in zh.values())<=1024
    disjoint(spans, [(h.addr,4) for h in hooks])
    if (HERE/"layout.py").is_file():
        layout = runpy.run_path(str(HERE/"layout.py"))
        disjoint(spans, list(layout["LIVE"].items()) + list(layout["ZERO"].items()))
    compile_menu(root,f,enabled)
    replay(root)
    print("PASS ARM menu compile, six external lists, legacy groups rejected, unchanged call indexes, no declared overlaps")


def resident(job, meta):
    """Run only resident personal menu callbacks, stock continuations are external."""
    sys.path.insert(0, str(job/"src"))
    import unicorn
    from tests.isp_guest import Guest, library, STOP
    from tests.card_files import MODE
    from packer.build_payload import read_elf_syms
    kit = job/"kit"
    lib = library(Path(unicorn.__file__).parent/"lib/unicorn.dll", HERE)
    lib.uc_close.argtypes = [ctypes.c_void_p]
    g = Guest(lib, b"", b"")
    try:
        g.sym = read_elf_syms(kit/"_build/gfx100s_pro_slot_a.elf")
        for region in meta["regions"]:
            path = kit/region["file"]
            assert path.resolve().parent == kit.resolve()
            g.put(region["address"], path.read_bytes())
        # Virtual state and existing stock call doubles from video/regress.py.
        for addr, val in ((0x00057e58,1), (0x01196dac,6), (0x023785dc,0), (0x01021470,1)):
            g.on(addr, lambda *_, v=val: v)
        calls = []
        g.on(0x0215debc, lambda group, value, *_: calls.append((group,value)) or 0)
        g.u8(MODE,5)
        ui, tail, out = 0x01c97eb8, 0x0089e101, 0x08020000
        g.u8(ui,44)
        g.u8(ui+0x6c,8)
        g.u8(ui+0x70,2)
        g.put(ui+0x6e,bytes((6,6)))
        initial = g.get(ui,128)

        def call(name,*args):
            return g.run(g.sym[name],STOP,args,limit=300000)

        for marker in (0,0x21):
            g.u8(tail,marker)
            for group in (0x406,0x408):
                for item in range(6):
                    g.u32(out,0xdeadbeef)
                    assert call("gfx_pro_hook_menu_pred",group,item,out)==0
                    for mode in range(4):
                        assert call("gfx_pro_hook_menu_gate",mode,group,item,out)==0
                    assert call("gfx_pro_hook_menu_get",group,out)==0 and g.w32(out)==0xdeadbeef
                    assert call("live_menu_commit",group,item)==0
                    assert g.r8(tail)==marker and g.get(ui,128)==initial
                for bad in (6,7,0x20,0x21,0x22,255,0xffffffff):
                    assert call("live_menu_commit",group,bad)==1
            for item in range(2):
                assert call("live_menu_commit",0x81f,item)==1
                assert call("gfxp_video_mode")==0 and g.r8(tail)==marker
            assert not calls and g.get(ui,128)==initial
        print("PASS resident ARM: 0x406/408 values 0..5, pred/get/gate/commit, 0x21 dormant, no nested stock store")
    finally:
        lib.uc_close(g.uc)


def main():
    if not __debug__:
        raise SystemExit("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--job")
    args = parser.parse_args()
    spans = ranges()
    with tempfile.TemporaryDirectory(prefix="video26_") as td:
        test_source(Path(td), spans)
    if args.job:
        if not args.job.startswith("run-") or Path(args.job).name != args.job:
            raise ValueError("Expected a job basename")
        job = PRO / "work/0.26.00" / args.job
        meta = json.loads((job/"kit/resident.json").read_text("utf8"))
        assert not set(meta["features"]).intersection(video.REMOVE_FEATURES)
        disjoint(spans, [(r["address"],r["size"]) for r in meta["regions"]])
        disjoint(spans, [(w["address"],4) for w in meta["words"]])
        assert not any(w["name"].startswith(("play_43_", "menu_tbl_mov_pixel", "gate_", "movie_size_line"))
                       for w in meta["words"])
        resident(job, meta)
        print("PASS VIDEO /",args.job)
    else:
        print("PASS VIDEO / source")


if __name__ == "__main__":
    main()
