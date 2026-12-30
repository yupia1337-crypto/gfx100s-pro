"""Personal 0.26.00. Keep the released Cinema video selectors and playback path.
The coordinator owns Cinema assembly and final resource placement.
SPDX-License-Identifier: GPL-2.0-only
"""
from pathlib import Path

FEATURES = ()
EXTRA_SITES = ()
MODULES = ("gfx100s-v9-og-dual-engine", "gfx100s-v10-highrate-50-60p")
REMOVE_FEATURES = ("cinema", "movie_table", "open_gate", "gate_rows")
TARGETS = ("features.py", "packer/menu_builder.py", "packer/gfxp_page.py",
           "payload/src/pro_native_menus.c", "payload/src/pro_menu_cancel.inc",
           "payload/src/gfxp_native.inc")


def one(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unexpected 0.25.00 video source: " + old[:68])
    return text.replace(old, new)


def features(text):
    # Keep every other ABI index. Only blank entries using the upstream
    # per-feature linker policy, never renumber an existing call table.
    anchor = '    if "messages" not in enabled:\n'
    text = one(text, anchor, '''    # Personal Cinema: the external release owns the size/rate lists and REC.
    if set(enabled) & {"cinema", "movie_table", "open_gate", "gate_rows", "open_gate_full",
                       "movie_raw", "mjpeg", "fhd75", "rate_75p", "movie_buffers"}:
        raise ValueError("Do not combine legacy movie patches with Cinema")
    gone = lambda n: n.startswith(("pro_gate_", "g_pro_gate_")) or n == "pro_movie_encoder_map"
    os_sources = drop(os_sources, lambda n: n in {"pro_gate_watch.c", "pro_gate_table.c", "pro_movie_encoder.c"})
    exports, shared, immutable = drop(exports, gone), drop(shared, gone), drop(immutable, gone)
    aapcs, zclob = blank(aapcs, gone), blank(zclob, gone)
''' + anchor)
    return one(text, 'HookSpec("movie_size_line", "menus",', 'HookSpec("movie_size_line", "open_gate",')


def builder(text):
    # The personal menu must leave both native size lists and both FPS lists intact.
    return one(text, '''                if True and not {"open_gate", "gate_rows"} <= set(enabled_features):
                    raise ValueError("Missing 2880x2160 support")''', '''                if ({"cinema", "movie_table", "open_gate", "gate_rows"} & set(enabled_features)
                        or not {PARENT_MOV_PIXEL, PARENT_MOV_PIXEL_Q, PARENT_MOV_FPS, PARENT_MOV_FPS_Q,
                                PARENT_MOV_BITRATE, PARENT_MOV_BITRATE_Q} <= stock_parents):
                    raise ValueError("Cinema requires unmodified movie selectors")''')


def page(text):
    # Same 2-row footprint and TID. No legacy on/off bit is presented.
    text = one(text, '("OPEN GATE 4:3", (OFF, ("ON", "ADD 2880x2160")))',
               '("MOVIE GUIDE", (("4K", "MOVIE MODE > 4K"), ("OG", "MOVIE MODE > OG")))')
    text = one(text, "'OPEN GATE 4:3': '全开画幅 4:3'", "'MOVIE GUIDE': '录像指引'")
    return one(text, "'ADD 2880x2160': '增加 2880x2160'",
               "'MOVIE MODE > 4K': '摄像模式 > 4K', 'MOVIE MODE > OG': '摄像模式 > OG'")


def native(text):
    # Keep cancel/card handling and the common menu epilogue. A normal zero
    # return continues the same native store, with the original unaltered value.
    first = text.index("    } else if (disp_grp == FUJI_DGRP_MOVIE_PIXEL && item_val < 2u")
    end = text.index("    } else if (disp_grp == FUJI_DGRP_MOVIE_BITRATE) {", first)
    original = text[first:end]
    if (original.count("gfx_pro_guard_record_fault(PRO_GUARD_ERR_BKUP_BLOCKED") != 2
            or "item_val > FUJI_MOV_PIX_STOCK_VAL_MAX" not in original
            or "item_val > FUJI_MOV_FPS_STOCK_VAL_MAX" not in original):
        raise ValueError("Movie store contract")
    text = one(text, original, '''    } else if (disp_grp == FUJI_DGRP_MOVIE_PIXEL || disp_grp == FUJI_DGRP_MOVIE_FPS) {
        /* Cinema 0x406 sizes 0..3, OG 4/5. The original 0x408 FPS list also ends at 5. */
        if (item_val > 5u) {
            gfx_pro_guard_record_fault(PRO_GUARD_ERR_BKUP_BLOCKED, item_val, (uint32_t)disp_grp);
            handled = 1u;
        } else handled = 0u;
''')
    # Disable the old application-owned selectors, also for stale tail bytes.
    for entry in ("pred", "get", "gate"):
        pos = text.index("uint32_t gfx_pro_hook_menu_" + entry + "(")
        at = text.index("    card_check();\n", pos) + len("    card_check();\n")
        if at > text.index("\n}", pos):
            raise ValueError("Missing movie menu entry: " + entry)
        suffix = "" if entry == "get" else " && item_val <= 5u"
        text = (text[:at] + "    if ((disp_grp == FUJI_DGRP_MOVIE_PIXEL || disp_grp == FUJI_DGRP_MOVIE_FPS)"
                + suffix + ") return 0u;\n" + text[at:])
    return one(text, "    gate_row_commit(disp_grp, item_val);",
               "    /* Native Cinema owns the size and rate. No legacy paired stores. */")


def cancel(text):
    # There is no 2880 selection and hence no 17/7 event in this build.
    start = text.index("/* 17/7: the application's selected row")
    end = text.index("static void cancel_restore(", start)
    text = one(text, text[start:end], "")
    for old in ("    uint32_t restore_pixel = b->movie[1] != a->movie[1];\n",
                "    uint32_t prior_pixel = restore_pixel && gfxp_row_2880();\n",
                "    if (restore_pixel) gfxp_row_changed(prior_pixel);\n",
                "    if (observe_pixel) gfxp_row_changed(prior_pixel);\n"):
        text = one(text, old, "")
    start = text.index("    uint32_t observe_pixel = (disp_grp == FUJI_DGRP_MOVIE_PIXEL")
    end = text.index("    uint32_t handled = menu_store(disp_grp, item_val);", start)
    return one(text, text[start:end], "")


def info(text):
    text = one(text, "    /* Never hide an active 4:3 selection. Resolve it via MOVIE MODE first. */\n"
              "    if (i == GP_VIDEO && !v && gp_get(i) && *PRO_MOV_PIX_MODE_PTR == 0x21u) return 1u;",
              "    /* Movie guide rows are browsable like FX STATUS. */")
    text = one(text, "    if (i == GP_REPORT) return 1u;",
               "    if (i == GP_REPORT || i == GP_VIDEO) return 1u;")
    start = text.index("        /* Enabling the row never selects a size.")
    end = text.index("#if GFXP_HAS_HDF", start)
    text = one(text, text[start:end], "")
    return one(text, "unsigned gfxp_video_mode(void) { return gp_get(GP_VIDEO); }",
               "unsigned gfxp_video_mode(void) { return 0u; } /* Legacy 2880 marker only. */")


def apply(root: Path):
    root = Path(root)
    files = [root / name for name in TARGETS]
    before = [path.read_text("utf8") for path in files]
    updated = [fn(data) for fn, data in zip((features, builder, page, native, cancel, info),
                                            before, strict=True)]
    for path, data in zip(files, updated, strict=True):
        path.write_text(data, encoding="utf8", newline="\n")
