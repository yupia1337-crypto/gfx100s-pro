"""GFX PRO 0.15.00. Reapply a valid UHD rate pair at the 2880 menu transition.
SPDX-License-Identifier: GPL-2.0-only
"""
from pathlib import Path
import re

BASE_JOB = "run-20261227-175309-784480"
ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "gfx-pro")
FILES = ("pro_native_menus.c", "gfxp_blackbox_writer.inc")


def once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"Unexpected Open Gate baseline near {before[:65]}")
    return source.replace(before, after)


def menu(source):
    # Reuse the paired restore, nested-store guard and stock MOVIE_FPS
    # setter. Never write either settings block, or retry on REC.
    source = once(source, """    if (rate <= (uint32_t)(full ? PRO_GATE_FULL_LAST : PRO_GATE_43_LAST)) return;
    /* Never substitute a rate if its original pair cannot be saved. */""", """    uint32_t target = full ? 0u : PRO_GATE_43_LAST, pair = 0u;
    if (rate <= (uint32_t)(full ? PRO_GATE_FULL_LAST : PRO_GATE_43_LAST)) {
        /* Only an ordinary UHD selection on entry into the enabled 2880
         * row. Do not normalize HFR, alternate formats or unknown rates. */
        if (row != PRO_MOV_PIX_GATE || !HAS_43 || s_rate_nested ||
            FUJI_UI_BLOCK[0] != 44u || FUJI_UI_BLOCK[0x6c] != 8u ||
            FUJI_UI_BLOCK[0x70] != 2u || *PRO_MOV_FPS_MODE_PTR || *PRO_MOV_FMT_MODE_PTR ||
            chosen > PRO_GATE_43_LAST || play > PRO_GATE_43_LAST) return;
        uint32_t replay = FUJI_UI_BLOCK[0x6f];
        if (!replay || replay > PRO_GATE_43_LAST+1u || replay == rate+1u) return;
        target = rate;
        pair = ((rate+1u)<<4) | (replay<<7);
        gfxp_bb_note(GFXP_BB_VIDEO, 5u, pair);
    }
    /* Never substitute a rate if its original pair cannot be saved. */""")
    source = once(source, "    STOCK_COMMIT(FUJI_DGRP_MOVIE_FPS, full ? 0u : PRO_GATE_43_LAST);",
                  "    STOCK_COMMIT(FUJI_DGRP_MOVIE_FPS, target);")
    return once(source, "    s_rate_play = (uint8_t)play;\n}",
                """    s_rate_play = (uint8_t)play;
    if (pair) gfxp_bb_note(GFXP_BB_VIDEO, 6u, pair); /* returned, not verified */
}""")


def writer(source):
    marker = "static uint32_t bb_video_value(uint32_t a,uint32_t b) {\n"
    return once(source, marker, marker + """    /* 2880 size-list transition only. Bits 4..9 hold the original
     * unequal, supported UI rates on both sides of one stock commit. */
    if ((a==5u || a==6u) && !(b&~0x3f0u)) {
        uint32_t rec=(b>>4)&7u, play=b>>7;
        return rec>=1u && rec<=4u && play>=1u && play<=4u && rec!=play;
    }
""")


def apply(src: Path):
    src = Path(src).absolute()
    job = src.parent
    if (src.name != "src" or src.resolve()!=src or job.parent != ROOT/"work/0.15.00"
            or not re.fullmatch(r"run-\d{8}-\d{6}-\d{6}",job.name)
            or (job/"prepared.txt").read_text("ascii").strip() != BASE_JOB):
        raise ValueError("Expected detached GFX PRO 0.15.00 job")
    files = [src/"payload/src"/name for name in FILES]
    if any(p.resolve()!=p or not p.is_file() or p.stat().st_nlink!=1 for p in files):
        raise ValueError("Unsafe Open Gate source destination")
    values = [fn(p.read_text("utf8")) for fn,p in zip((menu,writer),files,strict=True)]
    for p,value in zip(files,values,strict=True):
        p.write_text(value,encoding="utf8",newline="\n")
