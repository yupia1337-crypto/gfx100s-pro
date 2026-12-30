#include "gfxp_observe.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * GFX100S 2.13 ordinary save observation. See upstream JPEG_WRITER.md,
 * pro_capture.c, pro_multiframe.c and tests/trace_jpeg_writer.c.
 * The caller still submits exactly once. No file API, pixel access, retries,
 * sleeping or scheduling here. The queue never retains a job or a pointer.
 */
#include "gfxp_capture_event.h"
#include "gfxp_diag.h"
#include "lut_look.h"
#include "pro_hil_bridge.h"
#include "pro_native_menus.h"
#include "pro_named_lut.h"
#include "pro_display_touch_60hz.h"
#include "pro_time.h"

typedef uint32_t u32;
typedef uint8_t u8;
typedef u32 (*Save)(u8 *,u32,u8 *,u8 *);
#define SAVE_ORIGINAL ((Save)(uintptr_t)0x0229951Cu)
#define LOAD(p) __atomic_load_n((p),__ATOMIC_ACQUIRE)
#define UNKNOWN GFXP_CAPTURE_UNKNOWN

extern u32 gfxp_touch_mode(void);
extern u32 gfxp_hdf_mode(void);
extern u32 gfxp_capture_lut_source(u32 lut);

enum { DIR_AT=8, BASE_AT=17, STEM_LEN=25, PATH_AT=0x4330, STRIDE=624, STEM_AT=0x5141,
       RANGE_LIMIT=128 };

/* Every number in a stored range was observed. Never infer the missing
 * members of a burst or forget a component merely because time passed. */
typedef struct { u32 first, last; } Range;
typedef struct { u32 used; Range runs[RANGE_LIMIT]; } History;
static struct {
    u32 busy, seq, dropped;
    History drive[2];
} log_state;
_Static_assert(PRO_STEP_MS==10 && sizeof(log_state)<=2100, "check clock and history");

static void lose(void) {
    /* A contended producer never waits; even loss accounting has one try. */
    u32 n=LOAD(&log_state.dropped);
    if (n<UNKNOWN-1u)
        (void)__atomic_compare_exchange_n(&log_state.dropped,&n,n+1u,1,__ATOMIC_RELAXED,__ATOMIC_RELAXED);
}

/* 1 new, 0 already observed, -1 no room. At most 128 disjoint runs per
 * logical drive. A full table still accepts extensions and joins. */
static int remember(History *h,u32 key) {
    Range *before=0,*after=0;
    for (u32 i=0;i<h->used;i++) {
        Range *r=h->runs+i;
        if (key>=r->first && key<=r->last) return 0;
        if (r->last+1u==key) before=r;
        if (r->first==key+1u) after=r;
    }
    if (before && after) {
        before->last=after->last;
        *after=h->runs[--h->used];
    } else if (before) {
        before->last=key;
    } else if (after) {
        after->first=key;
    } else {
        if (h->used==RANGE_LIMIT) return -1;
        h->runs[h->used++]=(Range){key,key};
    }
    return 1;
}

/* A and B single-card jobs can legitimately reuse a DCF number. A mirrored
 * or split job reserves both numbers, in either component order. Unknown
 * routing is treated conservatively, without reporting a guessed drive.
 * There is no proven card generation or unique still tag. Same-drive reuse
 * of a number in the same folder remains ambiguous in this RAM session. */
static int first_component(const GfxpCaptureEvent *e) {
    const u32 key=(e->folder-100u)*9999u+e->number;
    int a=e->route==1u ? 1 : remember(&log_state.drive[0],key);
    int b=e->route==0u ? 1 : remember(&log_state.drive[1],key);
    if (!a || !b) return 0;
    if (a<0 || b<0) { lose(); return -1; }
    return 1;
}

static u32 decimal(const u8 *s,u32 n) {
    u32 v=0;
    for (u32 i=0;i<n;i++) {
        u32 digit=(u32)s[i]-'0';
        if (digit>9u) return 0;
        v=10u*v+digit;
    }
    return v;
}

static int legal(u8 ch) {
    return (ch>='A' && ch<='Z') || (ch>='0' && ch<='9') || ch=='_';
}

/* Only the current part's completed path is relevant. Its sibling may
 * describe a much older capture. Never copy a user prefix or folder name. */
static inline u8 gp_upper(u8 c) {
    return (u32)c-'a'<26u ? c-32u : c;
}

/* Return zero on success. Accept ASCII case variants of a complete type-0
 * local DCF name. A second complete name may serve as the corroborating
 * stem only if the extension and terminator also agree. */
static u32 identify(GfxpCaptureEvent *e,const u8 *job,u32 part,u32 zero) {
    const u8 *stem=job+STEM_AT, *file=job+PATH_AT+STRIDE*part;
    const u8 *p=file[0]?file:stem;
    u8 folded[30];
    if (zero) {
        if (!file[0]) return 1u;
        for (u32 i=0;i<sizeof(folded);i++) folded[i]=gp_upper(file[i]);
        p=folded;
    }
    u8 sep=p[2];
    if ((p[0]-'A'>1u && p[0]!='?') || p[1]!=':' ||
        (sep!='\\' && sep!='/') || p[3]!='D' || p[4]!='C' || p[5]!='I' || p[6]!='M' ||
        p[7]!=sep || p[16]!=sep) return 2u;
    for (u32 i=11;i<21;i++) if (i!=16u && !legal(p[i])) return 3u;
    e->folder=decimal(p+DIR_AT,3);
    e->number=decimal(p+21,4);
    if (e->folder<100u || !e->number) return 4u;
    if (stem[0]) {
        u32 end=STEM_LEN;
        if (stem[STEM_LEN]) {
            if (!zero || stem[STEM_LEN]!='.' || stem[29]) return 5u;
            end=29u;
        }
        for (u32 i=1;i<end;i++) {
            u8 c=zero ? gp_upper(stem[i]) : stem[i];
            if (p[i]!=c) return 6u;
        }
    }
    if (!file[0]) return part==2u ? 0u : 1u;
    const char *ext=part==2u?".RAF":".JPG";
    for (u32 i=0;i<5;i++) if (p[STEM_LEN+i]!=(u8)ext[i]) return 7u;
    const u8 *base=p+BASE_AT;
    if ((base[0]=='D' && base[1]=='S' && base[2]=='C' && base[3]=='F') ||
        (base[0]=='_' && base[1]=='D' && base[2]=='S' && base[3]=='F')) {
        for (u32 i=0;i<12;i++) e->filename[i]=(char)base[i];
    }
    return 0u;
}

static int menu_open(void) {
    return *(const volatile u8 *)(uintptr_t)PRO_MENU_OPEN_BYTE_ADDR!=0u;
}

/* No access to the highlighted row, LAST status, or any form of EXIF.
 * The ordinary UI getter could initialise the menu or read a pending LUT,
 * so sample the public RAM menu state directly and reject changes. */
static __attribute__((noinline)) void settings(GfxpCaptureEvent *e) {
    const ProNativeMenuState *s=&g_pro_menu_state;
    e->lut=e->lut_source=e->film=e->touch=e->hdf=UNKNOWN;
    if (menu_open() || LOAD(&s->magic)!=PRO_MENU_STATE_MAGIC) return;
    const u32 before=LOAD(&s->commit_count);
    const u32 lut=LOAD(&s->values[PRO_MENU_CUSTOM_3D_LUT]);
    const u32 film=LOAD(&s->pro_film_sim_mode);
    const u32 touch=gfxp_touch_mode(), hdf=gfxp_hdf_mode();
    const u32 source=gfxp_capture_lut_source(lut);
    if (menu_open() || before!=LOAD(&s->commit_count) || LOAD(&s->magic)!=PRO_MENU_STATE_MAGIC ||
        film!=LOAD(&s->pro_film_sim_mode) || lut!=LOAD(&s->values[PRO_MENU_CUSTOM_3D_LUT]) ||
        touch!=gfxp_touch_mode() || hdf!=gfxp_hdf_mode() || source!=gfxp_capture_lut_source(lut)) return;
    if (lut<=2u || pro_named_slot(lut)) {
        e->lut=lut;
        e->lut_source=source;
    }
    if (!film || (film>=PRO_FSIM_VAL_BASE && film<=PRO_FSIM_VAL_LAST)) e->film=film;
    if (touch<=2u) e->touch=touch;
    if (hdf<=3u) e->hdf=hdf;
}

/* 0.13.00. Last completed filter decision, plus one best-effort BB
 * explanation per reason per boot. No filenames or pointers in this trace.
 * An acceptance is an enqueue, never a claim that GP was persisted. */
enum {
    GP_ACCEPTED=0, GP_NO_JOB, GP_NO_MEDIA, GP_PART, GP_TYPE_ZERO, GP_OTHER_TYPE,
    GP_PLAYBACK, GP_COMPUTER, GP_UNPROVEN_NAME, GP_CHANGED, GP_REJECTED,
    GP_NO_STATUS, GP_STATUS, GP_MEDIA, GP_DCF, GP_DUP, GP_BUSY, GP_HISTORY, GP_QUEUE
};
_Static_assert(GP_QUEUE==18u, "Update BB SAVE 6 domain");
static u32 capture_reason, capture_reported;

__attribute__((used,noinline))
u32 gfxp_diag_capture(void) {
    u32 v=LOAD(&capture_reason);
    return v ? v-1u : 100u;
}

/* Share the old one-shot mask: W codes 1..18, type pairs 19..21,
 * local-name details 22..28. A busy producer does not spin. */
static __attribute__((noinline)) void capture_mark(u32 a,u32 value) {
    u32 shift=a==6u ? 0u : a==7u ? 18u : 21u;
    u32 bit=1u<<(shift+value), old=LOAD(&capture_reported);
    if (!(old&bit) &&
        __atomic_compare_exchange_n(&capture_reported,&old,old|bit,1,__ATOMIC_RELAXED,__ATOMIC_RELAXED))
        gfxp_bb_note(GFXP_BB_SAVE,a,value);
}
static void decision(u32 code) {
    __atomic_store_n(&capture_reason,code+1u,__ATOMIC_RELEASE);
    if (code) capture_mark(6u,code);
}

/* 0.14.00: playback conversion can also use type 0. Observe only the
 * original save reply, a shooting context at entry and the CURRENT part's
 * complete local path. Never ask the filesystem, use a sibling, assume a
 * number from a previous photo, or store the user's folder/prefix.
 * Type 2 keeps its original behavior. A nondefault name-list flag on a
 * type-2-only path still requires the extra matching stem. For type 0 the
 * stem can be empty. If present it must agree, as checked by identify(). */
/* Called only after the full current component, including its own
 * extension, is valid and any stem agrees byte-for-byte after its letter.
 * A local drive spelling may differ in case. Never use a sibling path.
 * A '?' in this component needs BOTH an explicit local stem and a unique
 * matching destination. An unknown route or two '?' markers prove nothing. */
static __attribute__((noinline)) u32 gp_path_reason(u32 raw,u32 stem,u32 route,u32 part,u32 zero) {
    u32 drive=raw&~32u, prefix=stem&~32u;
    if ((!zero || stem) && prefix-'A'>1u && stem!='?') return GP_NO_STEM;
    if (route>3u) return GP_NO_ROUTE;
    if (zero && drive-'A'<=1u && prefix-'A'<=1u && drive!=prefix) return GP_CONFLICT;
    if (raw=='?' && zero && part<2u && route!=2u) drive=prefix;
    if (drive-'A'>1u) return GP_NO_DRIVE;
    if (route==3u) route=part!=2u;
    if (route!=2u && route!=drive-'A') return GP_WRONG_ROUTE;
    return raw!=drive || (stem && stem!='?' && prefix!=stem) ? GP_LOCAL_PAIR : 0u;
}

#include "pro_room.h"
/* One producer under log_state.busy. No file service, addresses or wakeups.
 * An unnamed, RAF-first or unproven component invalidates the old label.
 * A concurrent read either sees a coherent snapshot or eleven dashes. */
static u32 bridge_key, bridge_info;

static PRO_ROOM_CODE __attribute__((minsize)) void bridge_save(const GfxpCaptureEvent *e,u32 level,u32 drive) {
    __atomic_store_n(&bridge_key,0u,__ATOMIC_RELEASE);
    if (e->kind!=GFXP_CAPTURE_JPG || !e->filename[0] || drive-'A'>1u ||
        !(e->route==drive-'A' || e->route==2u || (e->route==3u && drive=='B'))) return;
    u32 key=(e->folder*10000u+e->number)*10u+e->route+4u*(e->filename[0]=='_');
    u32 l='-', s='-', f='-';
    /* A stable personal SD table gets a dedicated Ynn suffix.
     * BB SAVE 8 still records the independent strength. */
    if (level<=4u && e->lut==PRO_YUPIA_FIRST) {
        if (e->lut_source==GFXP_CAPTURE_LUT_SD && !e->film) {
            l='Y'; s='2'; f='5';
        }
    } else if (level<=4u) {
        l=e->lut_source==GFXP_CAPTURE_LUT_RAM ? 'P'+e->lut-4u :
          e->lut>=10u ? 'A'+e->lut-10u : '0'+e->lut;
        s='0'+level;
    } else if (e->lut<=1u) l='0'+e->lut;
    if (l!='Y' && e->film!=UNKNOWN) f=e->film?'1'+e->film-PRO_FSIM_VAL_BASE:'0';
    __atomic_store_n(&bridge_info,l|(s<<8)|(f<<16),__ATOMIC_RELEASE);
    __atomic_store_n(&bridge_key,key,__ATOMIC_RELEASE);
}
PRO_ROOM_CODE void gfxp_diag_bridge(volatile char *dst) {
    u32 k=LOAD(&bridge_key), v=LOAD(&bridge_info);
    if (!k || k!=LOAD(&bridge_key)) {
        for (u32 i=0;i<11u;i++) dst[i]='-';
        return;
    }
    for (u32 i=8u;i;i--,k/=10u) dst[i-1u]=(char)('0'+k%10u);
    for (u32 i=8u;i<11u;i++,v>>=8u) dst[i]=(char)v;
}

/* Per accepted save callback with unproven identity, not a GP or
 * a durable-save claim. Keep BB sequence/time, never a guessed route/name.
 * 11/10: bits 4..5 component, 0..3 reason (1..8). */
static void gp_unproven(u32 part,u32 why) {
    if (part<2u) __atomic_store_n(&bridge_key,0u,__ATOMIC_RELEASE);
    gfxp_bb_note(GFXP_BB_SAVE,10u,(part<<4)|why);
}

static u32 observe(const u8 *job,u32 part,u32 now,u32 names,u32 zero,u32 shooting) {
    GfxpCaptureEvent e={0};
    u32 why=identify(&e,job,part,zero);
    if (why) {
        if (zero || shooting) gp_unproven(part,why);
        if (zero) return why==1u ? GP_TYPE_ZERO : GP_DCF;
        if (names) { capture_mark(9u,GP_BAD_NAME); return GP_UNPROVEN_NAME; }
        lose(); gfxp_bb_note(GFXP_BB_STORAGE,2u,0u); return GP_DCF;
    }
    const u32 route=job[0x4195];
    u32 drive=job[PATH_AT+STRIDE*part];
    if (names || zero) {
        u32 detail=gp_path_reason(drive,job[STEM_AT],route,part,zero);
        if (detail) {
            capture_mark(9u,detail);
            if (detail!=GP_LOCAL_PAIR) {
                if (zero || shooting) gp_unproven(part,8u);
                return GP_UNPROVEN_NAME;
            }
            drive=(drive=='?' ? job[STEM_AT] : drive)&~32u;
        }
    }
    e.route=route<=3u ? route : UNKNOWN;
    int first=first_component(&e);
    if (first<=0) return first ? GP_HISTORY : GP_DUP;
    e.seq=++log_state.seq;
    e.tick10=now;
    e.kind=part==2u ? GFXP_CAPTURE_RAF : GFXP_CAPTURE_JPG;
    /* No synthetic pre-save event for a path only identified on return. */
    if (names || zero) {
        gfxp_bb_note(GFXP_BB_SAVE,2u,e.kind);
        e.tick10=pro_steps();
    }
    const u32 epoch=gfxp_look_serial(), level=gfxp_strength_get();
    settings(&e);
    e.dropped=LOAD(&log_state.dropped);
    u32 accepted=gfxp_capture_enqueue(&e);
#if defined(__arm__)
    u32 stable=(e.lut_source==GFXP_CAPTURE_LUT_RAM || e.lut_source==GFXP_CAPTURE_LUT_SD) &&
            (e.lut==2u || pro_named_slot(e.lut)) && level<=4u &&
            gfxp_diag_look(1u)==e.lut+(e.lut_source==GFXP_CAPTURE_LUT_RAM ? 50u : 0u) &&
            gfxp_strength_get()==level && gfxp_look_serial()==epoch ? level : UNKNOWN;
    bridge_save(&e,stable,drive);
#endif
    if (accepted!=1u) {
        lose();
        gfxp_bb_note(GFXP_BB_STORAGE,1u,0u);
    } else {
        gfxp_bb_ref(e.seq,e.tick10);
#if defined(__arm__)
        if (stable<=4u)
            gfxp_bb_note(GFXP_BB_SAVE,8u,50u+25u*level);
#else
        (void)epoch; (void)level;
#endif
    }
    gfxp_bb_note(GFXP_BB_STORAGE,5u,e.route);
    return accepted==1u ? GP_ACCEPTED : GP_QUEUE;
}

/* 11/7 is only an observation of the type pair at the call boundary.
 * 1 = 0 to 0, 2 = 0 to 2, 3 = 2 to 0. Coalesce each pair once per boot.
 * The caller has a positive reply and clear status, but file identity,
 * queue acceptance and persistence are still separate checks. */
static u32 submit_still(const u8 *job,u32 part,const u8 *media,u32 names,
                        u32 before,u32 after,u32 mode) {
    u32 zero=!before || !after;
    if (after!=0u && after!=2u) return GP_CHANGED;
    if (job[0x935] || job[0x958]==1u) return GP_CHANGED;
    if (zero) {
        if (mode!=3u && mode!=5u) return GP_PLAYBACK;
        /* A name list and route can be filled by the save. Only flag 1
         * identifies transfer to a computer. Check that at both ends. */
        capture_mark(7u,before ? 3u : after ? 2u : 1u);
    } else if (job[0x958]!=names) return GP_CHANGED;
    if (media[0]) {
        /* A nonzero byte alone identifies neither a drive nor a failure.
         * Only an unchanged type-0 JPEG may proceed to observe(): require
         * the current part's full local path, DCF and matching route there.
         * Never infer a destination from a stem, sibling or media value. */
        if (before || after || part==2u) {
            if (!names && !zero) { lose(); gfxp_bb_note(GFXP_BB_STORAGE,3u,0u); }
            return GP_MEDIA;
        }
        /* Check the media-independent drive and route together in observe(). */
    }
    const u32 now=pro_steps();
    u32 clear=0;
    if (!__atomic_compare_exchange_n(&log_state.busy,&clear,1u,1,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) {
        lose();
        gfxp_bb_note(GFXP_BB_STORAGE,4u,0u);
        return GP_BUSY;
    }
    u32 code=observe(job,part,now,names,zero,mode==3u || mode==5u);
    __atomic_store_n(&log_state.busy,0u,__ATOMIC_RELEASE);
    return code;
}

__attribute__((minsize)) u32 gfxp_capture_save(u8 *job,u32 part,u8 *media,u8 *status) {
    dx_hit(DX_SAVE);
    u32 code=!job ? GP_NO_JOB : !media ? GP_NO_MEDIA : part>2u ? GP_PART : 0u;
    const u32 before=code ? 0u : job[0x906];
    if (!code && before!=0u && before!=2u) code=GP_OTHER_TYPE;
    if (!code && job[0x935]) code=GP_PLAYBACK;
    const u32 names=code ? 0u : job[0x958];
    if (names==1u) code=GP_COMPUTER;
    const u32 mode=code ? 0u : *(const volatile u8 *)(uintptr_t)PRO_HIL_FW_UI_MODE_ADDR;
    const u32 component=part==2u ? 2u : 1u;
    if (!code && !names && before) gfxp_bb_note(GFXP_BB_SAVE,1u,component);
    const u32 result=SAVE_ORIGINAL(job,part,media,status);
    if (!code) {
        code=result!=1u ? GP_REJECTED : !status ? GP_NO_STATUS : *status ? GP_STATUS : 0u;
        const u32 after=code ? 0u : job[0x906];
        if (!names && before && (code || after==2u))
            gfxp_bb_note(GFXP_BB_SAVE,code==GP_REJECTED ? 3u :
                         code==GP_NO_STATUS ? 5u : code ? 4u : 2u,component);
        if (!code) code=submit_still(job,part,media,names,before,after,mode);
    }
    decision(code);
    return result;
}
