/* SPDX-License-Identifier: GPL-2.0-only
 * 0.09.00 passive observations. One bounded attempt, no queue, timers, file
 * service or UI requests of our own. Only the existing writer orders events.
 */
#include "gfxp_observe.h"
#include "pro_room.h"
#include "pro_time.h"
#include "pro_hil_bridge.h"
#include "pro_soft_sleep.h"
#include "pro_native_menus.h"
#include "pro_named_lut.h"
#include "pro_display_touch_60hz.h"

#include "gfxp_diag.inc"
typedef uint32_t U;
#define LOAD(p) __atomic_load_n((p),__ATOMIC_ACQUIRE)
#define PUT(p,n) __atomic_store_n((p),(n),__ATOMIC_RELEASE)
#define R8(addr) (*(volatile const uint8_t *)(uintptr_t)(addr))
#define R16(addr) (*(volatile const uint16_t *)(uintptr_t)(addr))
#define MENU_OPEN R8(PRO_MENU_OPEN_BYTE_ADDR)
#define MODE R8(PRO_HIL_FW_UI_MODE_ADDR)
#define NEXT R8(0x01cbfc9bu) /* pro_live_assist.c live / going_down */
#define OFF R8(PRO_SS_FW_REASON_KEY_PWR_FLAG_ADDR)
_Static_assert(PRO_STEP_MS==10, "Clock unit changed");

/* 1..7: independent rendering stages. 8..11: AF, shutter, menu, power.
 * Only volatile status, not an event buffer. Tick arithmetic wraps. */
enum { AF=8, SCREEN=9, OPEN=10, POWER=11, ACTIVE=12, EXIT=13,
       PTR_SHARED=14, PTR_MONITOR=15, PREVIEW_ACTION=16, PREVIEW_PHASE=17, CHANNELS=18 };
PRO_ROOM_BSS static struct {
    U last[CHANNELS], time[CHANNELS];
    U rec[4], preview_seen;
    U video_at[4],video_screen,video_last,movie[3];
} obs;

static inline void submit(U tick,U kind,U a,U b) {
    GfxpBlackboxEvent ev={tick,kind,a,b};
    (void)gfxp_blackbox_enqueue(&ev);
}
/* One event per observed milestone. The clock is the camera tick, not
 * the time of power-on. No wake or I/O, including during a half press. */
static U first_seen26;
__attribute__((used,retain,noinline)) void gfxp_boot26(U phase) {
    if (!phase || phase>6u) return;
    U bit=1u<<phase;
    if (LOAD(&first_seen26)&bit) return;
    if (!(__atomic_fetch_or(&first_seen26,bit,__ATOMIC_RELAXED)&bit))
        submit(pro_steps(),GFXP_BB_STORAGE,26u,phase);
}
PRO_ROOM_CODE void gfxp_bb_ref(U seq,U tick) {
    submit(tick,GFXP_BB_GP_REF,seq,0);
}

/* Never spin. In particular, an unchanged preview cannot keep filling a
 * full queue. A competing observer can coalesce the same state change. */
static int change(U channel,U value,U tick,U gap) {
    U previous=LOAD(obs.last+channel);
    if (previous==value || (previous && tick-LOAD(obs.time+channel)<gap)) return 0;
    if (!__atomic_compare_exchange_n(obs.last+channel,&previous,value,1,
                                     __ATOMIC_ACQ_REL,__ATOMIC_RELAXED)) return 0;
    PUT(obs.time+channel,tick);
    return 1;
}

/* 6/10 and 6/11 use only the existing bounded BB queue. Separate lanes
 * prevent collisions with AF, GP, shutter, VIDEO or live filter counters. */
extern unsigned gfxp_preview_mode(void);
extern unsigned gfxp_preview_level(void);
PRO_ROOM_CODE U gfxp_preview_valid(U a,U b) {
    U m=b&3u;
    if (m==3u || (b&12u)==12u) return 0;
    if (a==10u) {
        U event=b>>7, choice=(b>>4)&7u;
        return choice<6u ? event<8u : choice==7u && event-2u<=6u;
    }
    if (a==13u) {
        U event=b>>7, choice=(b>>4)&7u;
        return choice-3u<3u && event<8u &&
               (event!=1u || (m==2u && (choice!=5u || (b&12u)==8u)));
    }
    if (a==12u) return (b&48u) && (b>>6)-1u<(m==2u ? 31u : 14u);
    U stage=(b>>6)&7u;
    return a==11u && b<2048u && (b&48u) && stage &&
           (m==2u || stage<=4u+m);
}
PRO_ROOM_CODE void gfxp_preview_emit(U a,U b) {
    U mode=gfxp_preview_mode(), level=gfxp_preview_level();
    if (mode>2u || level>2u || (b&15u)) return;
    b |= mode | (level<<2);
    if (!gfxp_preview_valid(a,b)) return;
    U now=pro_steps();
    /* A fresh 1 -> 3 must re-arm even for an identical second trial.
     * Live hits arrive only after the stage transition CAS succeeds. */
    /* One try per reason in a trial. Repeated frames never re-arm a
     * reason. The intent transition (6/11 phase 1) starts the next trial. */
    if (a==12u) {
        U bit=1u<<(b>>6), seen=LOAD(&obs.preview_seen);
        if (!(bit&seen) && __atomic_compare_exchange_n(&obs.preview_seen,&seen,seen|bit,1,
                                             __ATOMIC_RELAXED,__ATOMIC_RELAXED))
            submit(now,GFXP_BB_FILTER,a,b);
        return;
    }
    if (a==11u && (b&448u)==64u) PUT(&obs.preview_seen,0u);
    U lane=a==11u ? PREVIEW_PHASE : PREVIEW_ACTION;
    /* 6/10 and 6/13 have overlapping payloads. Keep their identities. */
    if (change(lane,b+1u+(a==13u ? 2048u : 0u),now,0u)) submit(now,GFXP_BB_FILTER,a,b);
}

/* Keep the last decision in each lane even if both loggers have stopped.
 * A return does not carry a size. Attribute it only to a single pending
 * decision at the same layer. Never turn a refusal into a return. */
static PRO_ROOM_CODE void gp_rec_note(U a, U b) {
    if (a-1u < 4u) {
        U v = !(a&1u) ? 'P' : (b&7u)==7u ? 'F' : 'R';
        PUT(obs.rec+2u+((a-1u)>>1), v);
    } else if (a-8u < 2u && b<=2u) {
        PUT(obs.rec+(a-8u), !b ? 'P' : b==1u ? 'M' : 'X');
    } else if (a-10u < 2u && b<=1u) {
        U *lane = obs.rec+(a-10u);
        U n = LOAD(lane)=='P', g = LOAD(lane+2)=='P';
        if (n==g) return;
        U pending = 'P';
        (void)__atomic_compare_exchange_n(lane+2u*g, &pending, '0'+b, 1,
                                          __ATOMIC_RELAXED, __ATOMIC_RELAXED);
    }
}
PRO_ROOM_CODE void gfxp_diag_recording(volatile char *dst) {
    for (U i=0;i<4u;++i) {
        U v=LOAD(obs.rec+i);
        dst[i+(i&2u)] = v ? (char)v : '-';
    }
}
PRO_ROOM_CODE void gfxp_bb_note(U kind,U a,U b) {
    if (kind==GFXP_BB_VIDEO) gp_rec_note(a,b);
    dx_note(kind,a);
    U now=pro_steps();
    if (kind==GFXP_BB_FILTER) {
        U channel=a;
        if (a==8u || a==9u) {
            /* Event numbers 8 and 9 already index AF and SCREEN internally.
             * Use separate state, keeping exactly the existing 250 ms gap. */
            if (b<1u || b>7u) return;
            channel=a==8u ? PTR_SHARED : PTR_MONITOR;
        } else if (!a || a>7u || (a==2u ? b==3u || b>51u : b>37u)) return;
        /* Coalesce repeated stage notifications and alternating live
         * settings. Never suppress explicit menu intent or photo results. */
        if (!change(channel,b+1u,now,a>=4u ? 25u : 0u)) return;
    }
    submit(now,kind,a,b);
    /* Distinct published tables can both return mode 4. Re-arm each
     * route once after publication. Keep per-frame coalescing otherwise. */
    if ((kind==GFXP_BB_LUT && (a==4u || a==5u)) ||
        (kind==GFXP_BB_MENU && a==8u && (b>>8)==0x82fu)) {
        PUT(obs.last+4,0u);
        PUT(obs.last+5,0u);
        /* Re-arm a card source on a new publication. Keep the timestamp
         * and a nonzero marker so repeated changes cannot skip the gap. */
        for (U i=PTR_SHARED;i<=PTR_MONITOR;++i) {
            U card=4u+1u;
            (void)__atomic_compare_exchange_n(obs.last+i,&card,~0u,1,
                                              __ATOMIC_ACQ_REL,__ATOMIC_RELAXED);
        }
    }
}

PRO_ROOM_CODE __attribute__((minsize)) void gfxp_bb_menu(U group,U value,U stage) {
    if (group==FUJI_DGRP_FILM_SIM || group==FUJI_DGRP_MOV_FILM_SIM) {
        if (value>PRO_FSIM_VAL_LAST) return;
    } else if (group==PRO_DGRP_BASE+PRO_MENU_CUSTOM_3D_LUT) {
        /* 10..12 are private card keys, not direct menu actions. */
        if ((value>9u || value==3u) && value!=PRO_YUPIA_FIRST &&
            !(stage>=3u && stage<=6u && value-0x91u<3u)) return;
        value=pro_named_wire(value);
    } else if (group==0x82fu) {
        if (value>4u) return;
        gfxp_bb_note(GFXP_BB_MENU,stage,(group<<8)|value);
        return;
    } else if (group==0x80du || group==0x80eu || group==0x80fu || group==0x81fu) {
        if (value>=((group==0x80du || group==0x80eu)?4u:group==0x81fu?2u:3u)) return;
    } else return;
    submit(pro_steps(),GFXP_BB_MENU,stage,(group<<8)|value);
}

PRO_ROOM_CODE void gfxp_bb_looks(void) {
    const ProNativeMenuState *s=&g_pro_menu_state;
    if (LOAD(&s->magic)!=PRO_MENU_STATE_MAGIC) return;
    U lut=LOAD(&s->values[PRO_MENU_CUSTOM_3D_LUT]);
    U film=LOAD(&s->pro_film_sim_mode);
    if (lut<PRO_NAMED_LIMIT && lut!=3u) gfxp_bb_note(GFXP_BB_FILTER,2,pro_named_wire(lut));
    if (!film || (film>=32u && film<=37u)) gfxp_bb_note(GFXP_BB_FILTER,3,film);
}

static int down(U mode) { return mode==14u || mode==15u; }

static void request(U code,U now) {
    if (change(POWER,code,now,0)) submit(now,GFXP_BB_POWER_REQ,code,0);
}

PRO_ROOM_CODE void gfxp_bb_exit(U stage) {
    if (stage==1u) {
        /* Top-panel flush on its own is not evidence of shutdown. */
        if (OFF) request(2,pro_steps());
        else if (down(NEXT)) request(3,pro_steps());
        else if (!down(MODE)) return;
    } else if (LOAD(obs.last+EXIT)!=1u) return;
    /* This call must reach the writer's stop latch even under contention.
     * The panel handler owns the two stages and never waits for a peer. */
    if (LOAD(obs.last+EXIT)==stage) return;
    PUT(obs.last+EXIT,stage);
    submit(pro_steps(),GFXP_BB_EXIT_STAGE,stage,0);
}

/* VIDEO 12..15. UI settings, never a recorder admission or clip result.
 * S1/S2 are exact key IDs at the existing UI receive point (no key-up,
 * repeat or synthetic flags). Do not gate them on a shutter screen. */
#include "pro_gate_table.h"
#include "pro_format_hooks.h"
extern unsigned gfxp_video_mode(void);

/* Low 16 bits: existing VIDEO 12..15. Above them: S1, S2, movie
 * screen actually observed with this setting. No implication of REC success.
 * A switch without UI data must not be attributed to either size. */
__attribute__((used,retain)) PRO_ROOM_CODE unsigned gfxp_video_snapshot(unsigned gate) {
    return gate<3u ? LOAD(obs.movie+gate) : 0u;
}
extern unsigned gfxp_preview_status(void);
PRO_ROOM_CODE void gfxp_video_panel(volatile char *dst) {
    static const char rates[]="--232425295059";
    U preview=gfxp_preview_status();
    volatile char *p=dst+56;
    p[0]=(preview&256u)?'B':(preview&1u)?'A':'S'; p[1]="-RFW"[(preview>>1)&3u];
    p[2]='0'+((preview>>3)&7u);
    p[3]=preview&64u?'N':'-'; p[4]=preview&128u?'C':'-';
    p[5]=' '; p[6]='-'; p[7]='-'; p[8]='-'; p[9]='-'; p[10]=' '; p[11]='R';
    for (U i=0;i<3u;i++) {
        U v=gfxp_video_snapshot(i);
        if (!v) continue;
        if (i==2u) {
            p=dst+62;
            p[0]='X'; p++;
        } else {
            p=dst+80u+i*24u;
            p[0]=i?'G':'N'; p[1]="-FUD"[v&3u];
            U rec=(v>>2)&14u, play=(v>>5)&14u;
            p[2]=rates[rec]; p[3]=rates[rec+1u]; p[4]='/';
            p[5]=rates[play]; p[6]=rates[play+1u];
            p[7]=' '; p[8]="-103"[(v>>12)&3u]; p[9]=' ';
            p[10]="-1234"[(v>>9)&7u]; p[11]=' '; p+=12;
        }
        p[0]=(v&0x10000u)?'1':'-';
        p[1]=(v&0x20000u)?'2':'-';
        p[2]=(v&0x40000u)?'R':'-';
    }
}

static inline int gp_movie_due(U *slot,U now,U gap) {
    U last=LOAD(slot), mark=now ? now : ~0u;
    if (last && now-last<gap) return 0;
    return __atomic_compare_exchange_n(slot,&last,mark,1,__ATOMIC_ACQ_REL,__ATOMIC_RELAXED);
}
static PRO_ROOM_CODE void gp_movie_ui(U event,U live,U now) {
    U key=event==PRO_SS_EVT_KEY_S1 ? 1u : event==PRO_SS_EVT_KEY_S2 ? 2u : 0u;
    if (!key && !live) return;
    U bit=(*(const volatile U *)(uintptr_t)PRO_HIL_FW_MOVIE_SW_WORD &
           PRO_HIL_FW_MOVIE_SW_BIT) ? 0x4000u : 0u;
    const volatile uint8_t *ui=(const volatile uint8_t *)(uintptr_t)PRO_GATE_UI_BLOCK;
    U movie=ui[0]==44u;
    if (!bit && !movie) {
        if (LOAD(&obs.video_last)) PUT(&obs.video_last,0u);
        if (LOAD(&obs.video_screen)) PUT(&obs.video_screen,0u);
        return;
    }
    U edge=0u;
    if (live) {
        U screen=R16(PRO_HIL_FW_LAST_SCR_NO_ADDR)==PRO_SS_SCR_MOVIE_REC;
        U prev=LOAD(&obs.video_screen);
        if (prev!=screen && __atomic_compare_exchange_n(&obs.video_screen,&prev,screen,1,
                __ATOMIC_ACQ_REL,__ATOMIC_RELAXED)) edge=screen;
    }
    if (key && !gp_movie_due(&obs.video_at[key],now,25u)) key=0u;
    if (edge && !gp_movie_due(&obs.video_at[3],now,50u)) edge=0u;
    if (!key && !edge && (!live || !gp_movie_due(&obs.video_at[0],now,50u))) return;
    if (movie) {
        /* UI layout: pro_gate_table.c, pro_movie_card.c, replay_movie_seconds.py.
         * 0x587 codes are settings, not MOVIE BITRATE menu row numbers.
         * Only output 1 is interpreted (4K setting with FHD recording). */
        U size=ui[0x6c], aspect=ui[0x70], rec=ui[0x6e], play=ui[0x6f];
        U rate=ui[0x587], out=ui[0x573];
        U width=size==7u ? 1u : size!=8u ? 0u : aspect==2u ? 2u : aspect==7u ? 3u : 0u;
        U selected=R8(PRO_FMT_TAIL_MOV_PIX_MODE_ADDR)==0x21u && gfxp_video_mode();
        bit|=0x8000u | width | (selected<<2) | ((rec<=6u ? rec : 0u)<<3) |
             ((play<=6u ? play : 0u)<<6) | ((rate<=3u ? rate+1u : 0u)<<9) |
             ((out==0u ? 2u : out==1u || out==3u ? out : 0u)<<12);
        if (ui[0]!=44u) {
            bit&=0x4000u;
            if (!bit) return;
        }
    }
    /* Keep the RAM view independent of BB admission. Never infer a key
     * from an AF update or a menu choice. A switch-only transition must not
     * erase the settings from the most recent ordinary or 2880 observation. */
    U *slot=obs.movie+((bit&0x8000u)?((bit>>2)&1u):2u);
    U prior=LOAD(slot);
    U seen=(key<<16)|(edge<<18);
    if (!((prior^bit)&0xbfffu)) seen|=prior&0x70000u;
    if (prior!=(bit|seen))
        (void)__atomic_compare_exchange_n(slot,&prior,bit|seen,0,__ATOMIC_ACQ_REL,__ATOMIC_RELAXED);
    if (key) submit(now,GFXP_BB_VIDEO,12u+key,bit);
    if (edge) submit(now,GFXP_BB_VIDEO,15u,bit);
    if (key || edge) return;
    U prev=LOAD(&obs.video_last);
    if (prev!=bit && __atomic_compare_exchange_n(&obs.video_last,&prev,bit,1,
            __ATOMIC_ACQ_REL,__ATOMIC_RELAXED)) submit(now,GFXP_BB_VIDEO,12u,bit);
}

PRO_ROOM_CODE void gfxp_bb_ui(U event) {
    U now=pro_steps(),mode=MODE,next=NEXT;
    /* Only the documented ring-OFF event. Key 6 has two edges, and the
     * inactivity timeout may instead lead to sleep. Neither is trusted. */
    if (event==PRO_SS_EVT_KEY_POWER_ALT) { request(1,now); return; }
    if (OFF) { request(2,now); return; }
    if (down(next)) { request(3,now); return; }
    if (next || (mode!=3u && mode!=4u && mode!=5u)) return;
    if (change(ACTIVE,1,now,0)) submit(now,GFXP_BB_ACTIVE,0,0);
    U menu=MENU_OPEN ? 1u : 2u;
    if (menu!=LOAD(obs.last+OPEN)) {
        U prior=LOAD(obs.last+OPEN);
        if (change(OPEN,menu,now,0) && (prior || menu==1u)) submit(now,GFXP_BB_MENU,menu,0);
    }
    if (mode!=4u) gp_movie_ui(event,mode==3u && menu==2u,now);
    if (menu==1u || mode!=3u) return;
    extern uint32_t tc_down26;
    if (LOAD(&tc_down26)) {
        U why=__atomic_exchange_n(&tc_down26,0u,__ATOMIC_ACQ_REL);
        if (why) submit(now,GFXP_BB_DOWN,why>>8,why&255u);
    }
    U screen=R16(PRO_HIL_FW_LAST_SCR_NO_ADDR);
    U s=screen==PRO_HIL_SCR_S1 || screen==PRO_HIL_SCR_S1_ALT ? 1u :
        screen==PRO_HIL_SCR_S2 ? 2u : screen==PRO_HIL_SCR_REC || screen==PRO_HIL_SCR_REC_ALT ? 3u : 0u;
    if (!s) return;
    if (s==3u) gfxp_boot26(2u);
    if (s==1u) gfxp_boot26(3u);
    U prior=LOAD(obs.last+SCREEN);
    if (change(SCREEN,s,now,0) && (prior || s!=3u)) submit(now,GFXP_BB_SHUTTER,s,0);
    U af=R8(PRO_HIL_FW_AF_STATUS_ADDR);
    prior=LOAD(obs.last+AF);
    if (af<=2u && change(AF,af+1u,now,0) && (prior || af)) submit(now,GFXP_BB_FOCUS,1,af);
}
