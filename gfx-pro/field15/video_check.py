"""Host tests for the 0.15.00 menu synchronizer, BB validator, and unchanged REC guard.
SPDX-License-Identifier: GPL-2.0-only
"""
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import video


HARNESS = r"""
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
enum { FUJI_DGRP_MOVIE_PIXEL=0, FUJI_DGRP_MOVIE_FPS=1, FUJI_DGRP_MOVIE_PLAY_FPS=2,
       FUJI_MOV_PIX_STOCK_VAL_MAX=3, FUJI_MOV_FPS_STOCK_VAL_MAX=5, PRO_MOV_PIX_FULL=32,
       PRO_MOV_PIX_GATE=33, PRO_MOV_FPS_VAL_BASE=32, FUJI_MOV_FPS_5994=5,
       HAS_43=1, HAS_FULL=0, HAS_75P=0, ROW=33, GFXP_BB_VIDEO=17 };
static uint8_t u[128], live[128], ext, fmt, pix;
static uint32_t saved[3], writes, ignore, stages[8], values[8], n, have, ui, active;
#define PRO_MOV_FPS_MODE_PTR (&ext)
#define PRO_MOV_FMT_MODE_PTR (&fmt)
#define PRO_MOV_PIX_MODE_PTR (&pix)
#define IS_GATE_ROW(v) ((v)==PRO_MOV_PIX_FULL || (v)==PRO_MOV_PIX_GATE)
#define __atomic_store_n(p,v,m) (*(p)=(v))
#define FUJI_UI_BLOCK u
#define RATE_KEPT(g) saved[g]
#define PRO_GATE_UI_BLOCK ((uintptr_t)u)
#define PRO_GATE_BLOCK ((uintptr_t)live)
#define TAIL ((uintptr_t)&pix)
#define R8(p) (*(uint8_t*)(uintptr_t)(p))
static struct { uint32_t last, refused; } g_pro_gate_table;
static uint32_t pro_gate_table_loaded(void) { return have; }
static uint32_t pro_gate_selected(const uint8_t *p) { return p==u ? ui : active; }
static uint32_t gfxp_gate_enabled(void) { return 1; }
static void gfxp_bb_note(uint32_t k,uint32_t a,uint32_t b) {
    assert(n<8 && k==17 && bb_video_value(a,b));
    stages[n]=a; values[n]=b; n++;
}
static void restore(unsigned group, unsigned value, unsigned unused) { saved[group]=value; }
static void STOCK_COMMIT(unsigned group, unsigned v) {
    if (group==FUJI_DGRP_MOVIE_PIXEL) { assert(v==0); return; }
    assert(group==FUJI_DGRP_MOVIE_FPS && v<=3);
    ++writes;
    if (!ignore) { u[110]=u[111]=(uint8_t)(v+1); saved[1]=saved[2]=v; }
}
"""

CHECK = r"""
static void reset(unsigned rec, unsigned play) {
    n=ignore=writes=ext=fmt=pix=s_rate_nested=s_rate_chosen=s_rate_play=0;
    memset(u,0,sizeof u);
    u[0]=44; u[108]=8; u[112]=2; u[110]=rec; u[111]=play;
    saved[1]=rec-1; saved[2]=play-1;
    have=ui=active=1;
}
static void enter(void) { gate_row_commit(FUJI_DGRP_MOVIE_PIXEL,PRO_MOV_PIX_GATE); }
int main(void) {
    for(unsigned stage=5;stage<=6;stage++) {
        unsigned count=0;
        for(unsigned b=0;b<=65535;b++) {
            unsigned legal=0;
            for(unsigned i=1;i<=4;i++) for(unsigned j=1;j<=4;j++)
                if(i!=j && b==i*16+j*128) legal=1;
            assert(bb_video_value(stage,b)==legal);
            count+=legal;
            assert(!bb_video_value(stage,b|0x10000));
        }
        assert(count==12);
    }
    for(unsigned i=1;i<=4;i++) for(unsigned j=1;j<=4;j++) {
        reset(i,j); enter();
        assert(pix==33 && u[110]==i && u[111]==i);
        if(i==j) assert(!writes && !n);
        else {
            assert(writes==1 && n==2 && stages[0]==5 && stages[1]==6);
            assert(values[0]==i*16+j*128 && values[0]==values[1]);
        }
        enter(); /* Same-row notification must not submit again. */
        assert(writes==(i!=j));
        memcpy(live,u,sizeof u);
        assert(rec_allowed(1) && stages[n-1]==2);
        assert(rec_allowed(3) && stages[n-1]==4);
        gate_row_commit(FUJI_DGRP_MOVIE_PIXEL,0);
        assert(!pix && saved[1]==i-1 && saved[2]==j-1);
        if(i==j) continue;
        reset(i,j); ignore=1; enter(); memcpy(live,u,sizeof u);
        assert(writes==1 && !rec_allowed(1) && !rec_allowed(3));
        assert(writes==1 && n==4 && stages[2]==1 && stages[3]==3);
        reset(i,j); enter(); memcpy(live,u,sizeof u);
        live[111]=j;
        assert(!rec_allowed(1) && !rec_allowed(3) && writes==1);
        live[111]=i; have=0;
        assert(!rec_allowed(1) && !rec_allowed(3) && writes==1);
        reset(i,j); enter();
        unsigned next=i%4;
        gate_row_commit(FUJI_DGRP_MOVIE_FPS,next); STOCK_COMMIT(FUJI_DGRP_MOVIE_FPS,next);
        gate_row_commit(FUJI_DGRP_MOVIE_PIXEL,0);
        assert(saved[1]==next && saved[2]==next);
    }
    for(unsigned k=0;k<12;k++) {
        reset(1,2);
        switch(k) {
            case 0: u[0]=0; break; case 1: u[108]=7; break; case 2: u[112]=7; break;
            case 3: u[111]=5; break; case 4: u[111]=6; break; case 5: u[111]=0; break;
            case 6: u[111]=255; break; case 7: saved[1]=255; break;
            case 8: saved[2]=5; break; case 9: ext=32; break;
            case 10: fmt=32; break; case 11: s_rate_nested=1; break;
        }
        enter(); assert(!writes && !n);
    }
    reset(6,1); enter(); assert(writes==1 && u[110]==4 && u[111]==4 && !n);
    gate_row_commit(FUJI_DGRP_MOVIE_PIXEL,2); assert(saved[1]==5 && saved[2]==0);
    reset(1,2); have=ui=active=0; assert(rec_allowed(1) && rec_allowed(3) && !n && !writes);
    puts("C host: 4 matches, 12 repairs, repeated notification, paired restore, user override, 12 exclusions");
    puts("C host: ignored set, active mismatch and table mismatch still refuse both paths, no REC retry");
    puts("C host: BB 17/5 and 17/6 each accept exactly 12 known unequal UI pairs; stock paths retained");
    return 0;
}
"""


def section(text, start, end):
    i=text.index(start)
    return text[i:text.index(end,i)]


CONTROL = r"""
int main(void) {
    for(unsigned i=1;i<=4;i++) for(unsigned j=1;j<=4;j++) {
        if(i==j) continue;
        reset(i,j); enter();
        assert(pix==33 && !writes && u[110]==i && u[111]==j);
        memcpy(live,u,sizeof u);
        assert(!rec_allowed(1) && !rec_allowed(3));
        assert(n==2 && stages[0]==1 && stages[1]==3);
    }
    puts("0.14.00 host control: all 12 mismatched pairs rejected at both UI and service");
    return 0;
}
"""


def fixture(native, writer, gate, header, *, control=False):
    rate = section(header,"static inline uint32_t pro_movie_rate", "/* Read over USB")
    table = section(header, "enum { PRO_GATE_TABLE_STOCK", "enum { PRO_GATE_UI_BLOCK")
    decide = section(gate, "static uint32_t bb_rate", "/* 0x01F83014")
    valid = section(writer,"static uint32_t bb_video_value", "static uint32_t bb_known")
    menu = section(native,"static uint8_t s_rate_chosen", "#else")
    # Replace only existing stock callback dispatch with test doubles.
    menu = re.sub(r'\(\(void \(\*\)\(uint32_t, uint32_t, uint32_t\)\)0x[0-9A-F]+u\)', 'restore', menu)
    menu = re.sub(r'\(\(void \(\*\)\(uint32_t, uint32_t\)\)0x[0-9A-F]+u\)', 'STOCK_COMMIT', menu)
    assert '0x010' not in menu and '0x021' not in menu
    source = HARNESS.replace("static void gfxp_bb_note",table+rate+valid+"static void gfxp_bb_note")
    checks = CHECK[:CHECK.index("int main(void)")] + CONTROL if control else CHECK
    return source + menu + decide + checks


def compile_run(source):
    with TemporaryDirectory(prefix="gfx-video-") as td:
        work=Path(td)
        compiler=next(p for root in ("C:/Program Files","C:/Program Files (x86)")
                      for p in Path(root,"Microsoft Visual Studio").glob("*/*/Common7/Tools/VsDevCmd.bat"))
        (work/"video.c").write_text(source,encoding="utf8")
        (work/"compile.cmd").write_text(
            f'@call "{compiler}" -no_logo -arch=x64\n@if errorlevel 1 exit /b 1\n'
            '@cl /nologo /std:c11 /utf-8 /O2 video.c\n',encoding="ascii")
        subprocess.run(["cmd.exe","/d","/c","compile.cmd"],cwd=work,check=True)
        subprocess.run([str(work/"video.exe")],cwd=work,check=True)


def verify(job):
    assert job.resolve()==job and (job/"prepared.txt").read_text("ascii").strip()==video.BASE_JOB
    assert (job/"version.txt").read_text("ascii").strip()=="0.15.00"
    base=video.ROOT/"work/0.14.00"/video.BASE_JOB/"src/payload/src"
    app=job/"src/payload/src"
    for name in ("pro_gate_table.c","pro_gate_table.h","pro_movie_card.c",
                 "pro_movie_limit.c","pro_movie_encoder.c","pro_format_hooks.c"):
        assert (base/name).read_bytes()==(app/name).read_bytes(), name
    menu,writer=(app/name for name in video.FILES)
    text=menu.read_text("utf8")
    before=video.menu((base/menu.name).read_text("utf8"))
    assert section(text, "static uint8_t s_rate_chosen", "#else")==section(before,"static uint8_t s_rate_chosen","#else")
    assert "gate_row_commit(disp_grp, item_val);" in text and "!gp_get(GP_VIDEO)" in text
    writer_text=writer.read_text("utf8")
    expected=video.writer((base/writer.name).read_text("utf8"))
    for source in (writer_text,expected):
        assert "case GFXP_BB_VIDEO: return bb_video_value(a,b);" in source
    assert section(writer_text,"static uint32_t bb_video_value","static uint32_t bb_known")==section(
        expected,"static uint32_t bb_video_value","static uint32_t bb_known")
    gate=(app/"pro_gate_table.c").read_text("utf8")
    header=(app/"pro_gate_table.h").read_text("utf8")
    compile_run(fixture((base/menu.name).read_text("utf8"), (base/writer.name).read_text("utf8"),
                        gate,header,control=True))
    compile_run(fixture(text,writer_text,gate,header))
    print("Host callbacks only. Actual camera start, stop and clip remain unverified.")


if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=2 or not re.fullmatch(r"run-\d{8}-\d{6}-\d{6}",sys.argv[1]):
        raise SystemExit("video_check.py run-YYYYMMDD-HHMMSS-ffffff")
    verify(video.ROOT/"work/0.15.00"/sys.argv[1])
    print("PASS VIDEO /",sys.argv[1])
