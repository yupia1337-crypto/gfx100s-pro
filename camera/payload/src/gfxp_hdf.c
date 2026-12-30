#pragma clang attribute push (__attribute__((minsize)), apply_to=function)
#include "gfxp_observe.h"
/* SPDX-License-Identifier: GPL-2.0-only
 *
 * Original HDF substage only. The photograph, its spatial
 * low-pass image and their destination are owned by stock. We pass all
 * three through unmodified. Only a shot-local, 256-byte tone-dependent
 * mixing table is different during the stock DSP call.
 *
 * Public interfaces:
 *   pro_clarity_probe.c / tests/replay_clarity_probe.py  (2.13 stage 102)
 *   pro_memory.c, pro_play_preview.c, pro_multiframe.c  (shot ownership)
 *   pro_live_nd_dgo_hook.c                              (live window)
 * Negative Clarity and signed table convention: see HANDOFF.md. No
 * exposure, EEPROM, RAW data, movie buffer or reserved memory writes.
 */
#include <stdint.h>
#include "pro_clarity_probe.h"
#include "pro_memory.h"
#include "pro_multiframe.h"
#include "pro_hw_lut_rawconv.h"

typedef uint32_t u32;
typedef uint64_t u64;
typedef uint8_t u8;
typedef int8_t s8;
typedef u32 (*Stage)(void *, const u32 *, const u32 *, const u32 *, u32);
#define STOCK ((Stage)(uintptr_t)0x022BA47Cu)
#define R8(p) (*(volatile const u8 *)(uintptr_t)(p))
#define R32(p) (*(volatile const u32 *)(uintptr_t)(p))

extern unsigned gfxp_hdf_mode(void);
enum {
    N = 256, TABLE_IN_BLOCK = 0x400, BLOCK = 1u << 24,
    IMAGE_BYTES = PRO_CLP_LINE * PRO_CLP_LINES,
    CLARITY_POOL = 83, ROWS = 512, WINDOWS = 85
};

/* One nonblocking lock for the two gain buffers, alongside lab_record. */
__attribute__((section(".pro_late_state"),aligned(8)))
static struct {
    u32 busy;
    s8 saved[N];
    s8 proposed[N];
} work;

/* Last attempt at this DSP stage, not the status of the card writer.
 * A shot with zero Clarity skips the stage entirely. */
enum HdfStatus {
    IDLE = 0, SENT = 1, NEGATIVE_CLARITY = 2, UNSUPPORTED = 3,
    NO_WINDOW = 4, BUSY = 5, BAD_GAIN = 6, CHANGED = 7
};
/* A UI reset during a slow shot wins even if the same level was selected
 * again. The top 16 bits identify the menu generation, not a photo count. */
static u32 recent;
void gfxp_hdf_reset_status(void) {
    u32 old = __atomic_load_n(&recent, __ATOMIC_ACQUIRE);
    while (!__atomic_compare_exchange_n(&recent, &old, (old + 0x10000u) & 0xffff0000u,
                                        0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {}
}
unsigned gfxp_hdf_status(void) {
    u32 mode = gfxp_hdf_mode();
    if (!mode || mode > 3u) return IDLE;
    if (__atomic_load_n(&work.busy, __ATOMIC_ACQUIRE)) return BUSY;
    u32 value = __atomic_load_n(&recent, __ATOMIC_ACQUIRE);
    return ((value >> 8) & 255u) == mode ? (value & 255u) : IDLE;
}

/* Cubic Hermite ramp in 0..256. All products fit in 32 bits. */
static u32 ramp(u32 y, u32 lo, u32 span) {
    if (y <= lo) return 0;
    if (y >= lo + span) return 256u;
    u32 x = ((y - lo) * 256u + span / 2u) / span;
    return (x * x * (768u - 2u * x) + 32768u) >> 16;
}

/* The hardware has already made the spatial blur at multiple scales. Shape
 * its gain at four knees. Hold deep shadows, protect the lower midtones,
 * open the upper-midrange shoulder, taper the brightest cores. The same
 * calibrated stock table entry sets the sign in all three modes. */
static void curve(u32 mode, int sign, u32 unit) {
    const u32 amount = mode == 1u ? 48u : mode == 2u ? 80u : 116u;
    for (u32 y = 0; y < N; ++y) {
        u32 q = 10u * ramp(y, 12, 56) + 21u * ramp(y, 80, 74)
              + 123u * ramp(y, 147, 84) - 16u * ramp(y, 238, 17);
        u32 magnitude = (unit * amount * q + (1u << 19)) >> 20;
        if (magnitude > 124u) magnitude = 124u;
        work.proposed[y] = (s8)(sign * (int)magnitude);
    }
}

/* The three stage-102 descriptors must be separate aligned full-resolution
 * images. The table must be in a different block; the published probe
 * takes its high address word from the first descriptor. */

/* Same bounds as the 0.23.05 reader. Return only the first rejection,
 * never an image address or any pixel content. */
static __attribute__((noinline,minsize)) u32 image_fault(const u32 *d) {
    if (!d || ((uintptr_t)d & 3u)) return 1u;
    if (d[7]!=PRO_CLP_LINE) return 2u;
    if (d[8]!=PRO_CLP_LINE) return 3u;
    if (d[9]!=PRO_CLP_LINES) return 4u;
    if (d[3]!=1u) return 5u;
    if (d[2] & (BLOCK-1u)) return 6u;
    return d[2] > (u32)(0u-IMAGE_BYTES) ? 7u : 0u;
}
static __attribute__((noinline)) u64 image(const u32 *d) {
    return image_fault(d) ? 0 : ((u64)1u << 32) | d[2];
}

static u32 overlaps(u64 a, u64 b) {
    /* Both images have passed image_fault: identical high words and
     * no crossing of the next boundary. Use the exact unsigned distance. */
    u32 x=(u32)a,y=(u32)b;
    return (x>y ? x-y : y-x)<IMAGE_BYTES;
}

static u32 single_photo(void) {
    /* pro_play_preview and pro_multiframe: stationary shooting layout,
     * single-shot drive, no imminent move to playback or power-off. */
    return R8(0x01CBFC98u) == 3u && !R8(0x01CBFC9Bu) && !R8(0x01C97EBCu) &&
           (R32(0x01CBF4D8u) & 0x2008u) == 0x2000u &&
           !R8(0x0399B348u) && R8(0x02FECD64u) > 8u && R8(0x034E1768u) == 2u;
}

typedef struct {
    ProMemRow row;
    u64 pa;
    u32 va;
    u32 handle;
} GainTable;

static u32 still_held(GainTable *t) {
    return R8(0x034E1768u) == 2u && pro_mem_row_there(&t->row) &&
           lnd_nd_stock_span(t->va, t->pa, N, t->handle, 2u);
}

/* Use an already live stock window exclusively. A missing or stale
 * mapping costs this shot its effect; we never guess a VA or create an
 * alias. Neither image pixels nor arbitrary masked addresses are read. */
static u32 lookup(GainTable *t, u32 tag) {
    if (!tag || tag > 0x7fffu) return 0;
    volatile const u32 *r = (volatile const u32 *)(uintptr_t)0x0399FBD0u;
    u32 i;
    for (i = 0; i < ROWS; ++i, r += 14) {
        if ((r[0] & 0xffffffu) != (tag | CLARITY_POOL << 16)) continue;
        if (r[4] != (u32)t->pa - TABLE_IN_BLOCK || r[5] != (u32)(t->pa >> 32)) continue;
        if (r[8] < TABLE_IN_BLOCK + N) return 0;
        t->row = (ProMemRow){i, r[0], r[2] & 255u, r[4], r[5]};
        break;
    }
    if (i == ROWS) return 0;
    volatile const u32 *s = (volatile const u32 *)(uintptr_t)0x034E1770u;
    for (i = 0; i < WINDOWS; ++i, s += 8) {
        if (!s[1] || s[4] != t->row.pa || s[5] != t->row.pa_hi) continue;
        t->va = s[2] + TABLE_IN_BLOCK;
        t->handle = s[1];
        if (still_held(t)) return 1;
    }
    return 0;
}

static void publish(GainTable *t, const s8 *source) {
    volatile s8 *to = (volatile s8 *)(uintptr_t)t->va;
    for (u32 y = 0; y < N; ++y) to[y] = source[y];
    pro_hwlut_dcache_clean_range((const void *)(uintptr_t)t->va, N, 0);
}

static __attribute__((noinline,minsize)) u32 prepare(GainTable *t, const u8 *job, const u32 *a, const u32 *b,
                   const u32 *o, u32 lut, u32 mode) {
    if (!job || !single_photo() || job[0x906] != 2u || (lut & (BLOCK - 1u)) != TABLE_IN_BLOCK)
        return UNSUPPORTED;
    int clarity = (s8)job[0x5e6a];
    if (clarity > -1 || clarity < -5) return NEGATIVE_CLARITY;
    u64 photo = image(a), blur = image(b), out = image(o);
    if (!photo || !blur || !out || overlaps(photo, blur) || overlaps(photo, out) || overlaps(blur, out))
        return UNSUPPORTED;
    t->pa = ((u64)a[3] << 32) | lut;
    /* The table and all validated images share a high word. As
     * image_fault excludes wrapping spans, unsigned deltas are exact. */
    if (lut-(u32)photo<IMAGE_BYTES || lut-(u32)blur<IMAGE_BYTES || lut-(u32)out<IMAGE_BYTES)
        return UNSUPPORTED;
    u32 tag = job[0x2c] | ((u32)job[0x2d] << 8);
    if (!lookup(t, tag)) return NO_WINDOW;
    volatile const s8 *from = (volatile const s8 *)(uintptr_t)t->va;
    for (u32 y = 0; y < N; ++y) work.saved[y] = from[y];
    int base = work.saved[64];
    if (!base || base < -124 || base > 124) return BAD_GAIN;
    /* Reject a mixed-sign or malformed source rather than treating data
     * that only resembles a table as one of our calibration curves. */
    for (u32 y = 0; y < N; ++y)
        if (base * (int)work.saved[y] < 0 || work.saved[y] == -128) return BAD_GAIN;
    u32 absbase = (u32)(base < 0 ? -base : base);
    u32 strength = (u32)-clarity;
    u32 unit = (absbase * 4u + strength / 2u) / strength;
    if (unit > 40u) unit = 40u;
    curve(mode, base < 0 ? -1 : 1, unit);
    if (!single_photo() || !still_held(t) || gfxp_hdf_mode() != mode) return CHANGED;
    for (u32 y = 0; y < N; ++y) if (from[y] != work.saved[y]) return CHANGED;
    publish(t, work.proposed);
    return SENT;
}

/* Normal AAPCS, including argument five on the caller's stack. The stock
 * DSP runs exactly once and owns all timeouts, completion, errors and
 * output geometry. Never restore through an old or repurposed window. */
static __attribute__((noinline)) u32 gfxp_hdf_stock_stage(void *frame, const u32 *a, const u32 *b, const u32 *out, u32 lut) {
    u32 prior = __atomic_load_n(&recent, __ATOMIC_ACQUIRE);
    u32 mode = gfxp_hdf_mode(), idle = 0;
    if (!mode || mode > 3u)
        return STOCK(frame, a, b, out, lut);
    if (!__atomic_compare_exchange_n(&work.busy, &idle, 1u, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) {
        return STOCK(frame, a, b, out, lut);
    }
    gfxp_bb_note(GFXP_BB_PROCESS,1u,mode);
    GainTable t;
    u32 status = prepare(&t, (const u8 *)frame, a, b, out, lut, mode);
    u32 result = STOCK(frame, a, b, out, lut);
    if (status == SENT) {
        status = CHANGED;
        if (still_held(&t)) {
            volatile const s8 *now = (volatile const s8 *)(uintptr_t)t.va;
            u32 i = 0;
            while (i < N && now[i] == work.proposed[i]) ++i;
            if (i == N && still_held(&t)) {
                publish(&t, work.saved);
                status = SENT;
            }
        }
    }
    u32 next = (prior & 0xffff0000u) | (mode << 8) | status;
    __atomic_compare_exchange_n(&recent, &prior, next, 0, __ATOMIC_RELEASE, __ATOMIC_RELAXED);
    __atomic_store_n(&work.busy, 0u, __ATOMIC_RELEASE);
    gfxp_bb_note(GFXP_BB_PROCESS,2u,status);
    return result;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Post-development photo pass for the existing 2.13 Clarity stage 102.
 * The caller owns photo, blur, result and table until this function returns.
 * There is no access to the card, RAW, another shot or the display buffer.
 * No effect enabled: use the exact pre-0.23 path.
 */
/* One arm of the workspace in late BSS. Protected by the same shot lock.
 * On desktop both arrays belong to one per-request allocation. */
__attribute__((section(".pro_late_state"), aligned(8))) static uint8_t lab_fine[97u*73u];
#define GFXP_OPTICS_FINE(x) lab_fine
#include "render_optics.h"
_Static_assert(sizeof(lab_fine)==GFXP_OPTICS_NODES,"fine grid");
#include "render_stamp.h"
#include "pro_timecode_sync.h"

extern unsigned gfxp_lab_get(unsigned);
extern unsigned gfxp_wall_date(void);
extern unsigned gfxp_wall_date_ready(void);

enum { FX_PENDING=1, FX_OK, FX_DARK, FX_STOCK, FX_SHAPE, FX_BUSY,
       FX_NOVIEW, FX_NODATE, FX_STOPPED, FX_PARTIAL, FX_DATE, FX_ORDER,
       FX_NO_CHANGE, FX_DATE_SKIP };
/* Dedicated zeroed, writable area in the established application table
 * segment. It has no pointers and is not shared with an actual menu. */
__attribute__((used, section(".pro_menu_tables"), aligned(8))) GfxpOptics g_gfxp_lab_light;
_Static_assert(sizeof(GfxpOptics)<=22000,"optical workspace");
__attribute__((section(".pro_late_state"), aligned(8)))
static struct { u32 lock, result, date, manual, last; } lab_record;
__attribute__((section(".pro_late_state"), aligned(8)))
static struct { u32 stock, gate; } lab_diag;
#define FX_LOAD(x) __atomic_load_n(&(x), __ATOMIC_ACQUIRE)
#define FX_STORE(x,v) __atomic_store_n(&(x), (v), __ATOMIC_RELEASE)
__attribute__((used,retain,noinline)) unsigned gfxp_lab_shot(unsigned n)
{
    return n==1u ? FX_LOAD(lab_record.date) :
           n==2u ? FX_LOAD(lab_record.manual) :
           n==3u ? FX_LOAD(lab_record.last) :
           n==4u ? FX_LOAD(lab_diag.stock) :
           n==5u ? FX_LOAD(lab_diag.gate) : FX_LOAD(lab_record.result);
}

/* Use the local six-byte calendar interface already used by timecode.
 * Dates are either explicitly selected or checked as civil dates. */
static __attribute__((noinline,minsize)) u32 lab_calendar(u32 *source)
{
    *source=0;
    if (!gfxp_wall_date_ready()) return 0;
    u32 d = gfxp_wall_date();
    if (d) {
        d = gfxp_stamp_ymd(d/10000u,d/100u%100u,d%100u);
        if (d) *source=2u;
        return d;
    }
    uint8_t when[8] = {255,0,0,255,255,255,0,0};
    ((void (*)(uint8_t *))(uintptr_t)PRO_TC_FN_RTC_GET)(when);
    d = gfxp_stamp_rtc_yy(when);
    if (d) *source=1u;
    return d;
}

/* Preview reads the same validated manual date or local calendar.
 * Called from the worker, never from a display interrupt. */
u32 gfxp_fx24_date(void) {
    u32 source;
    return lab_calendar(&source);
}

/* The small Clarity copy is the whole 11664 x 8749 sensor area, with
 * centred masks for the different aspect settings. Use the same size
 * functions as pro_play_preview. A 35 mm crop does not take this path. */
typedef struct { u32 w,h,origin; } PrintRect;
static u32 lab_rect(const u8 *frame, PrintRect *r)
{
    u32 shape = frame[0x8da];
    if (shape > 6u || frame[0xd46]>2u) return 0u;
    u32 w=11648u, h=8736u;
    if (shape) {
        typedef u32 (*Size)(u32,u32);
        w=((Size)(uintptr_t)0x012DAED4u)(0,shape);
        h=((Size)(uintptr_t)0x012DB044u)(0,shape);
    }
    if ((w & 1u) || w<2048u || h<2048u || w>11664u || h>8749u) return 0u;
    r->w=w; r->h=h;
    r->origin=((8749u-h)/2u)*PRO_CLP_LINE+((11664u-w)&~3u);
    return 1u;
}
static u32 lab_print(const PrintRect *r, u8 *mem, u32 at, u32 count, u32 date, u32 style)
{
    u32 left=r->origin, limit=left+r->h*PRO_CLP_LINE;
    u32 lo=at>left ? at:left, hi=at+count<limit ? at+count:limit;
    if (lo>=hi) return 0;
    return gfxp_stamp_block(mem+(lo-at),lo-left,hi-lo,r->w,r->h,PRO_CLP_LINE,
                            GFXP_STAMP_YYCBCR,date,style,85u);
}

/* Keep playback conversion, burst, movie and power transitions out. Playback
 * may be waiting for this still (the same transition as pro_play_preview). */

static __attribute__((noinline,minsize)) u32 lab_blocked(const u8 *job, const u32 *dest, u64 pa, unsigned tag)
{
    if (!job || !pa || !tag || tag>0x7fffu || image(dest)!=pa ||
        ((u32)job[0x2c]|((u32)job[0x2d]<<8))!=tag) return 5u;
    unsigned kind=job[0x906];
    if ((kind && kind!=2u) || job[0x935] || job[0x958]==1u) return 6u;
    if (!job[0x5e6a] || (s8)job[0x5e6a] < -5 || (s8)job[0x5e6a]>5) return 7u;
    unsigned next=R8(0x01CBFC9Bu);
    if (R8(0x01CBFC98u)!=3u || (next && next!=4u)) return 8u;
    if (R8(0x01C97EBCu) || R8(0x0399B348u)) return 9u;
    if ((R32(0x01CBF518u)&0x04000000u) ||
        (R32(0x01CBF4D8u)&(kind ? 8u : 0x2008u))!=(kind ? 0u : 0x2000u) ||
        R8(0x01CC0036u)) return 10u;
    return 0u;
}
static inline u32 lab_still(const u8 *job, const u32 *dest, u64 pa, unsigned tag)
{
    return !lab_blocked(job,dest,pa,tag&65535u) &&
           (tag>>16)==(job[0x906]|((u32)job[0x5e6a]<<8));
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Type zero also occurs during playback. Require an active single capture
 * and a new output, independently of the original stage's numeric reply.
 * Sample luma only, on this worker's stack, without recording image data.
 * Windows 1, 6, 11 are full and well inside the frame. Always close before
 * entering the stock stage. The ordinary read pass revisits these points.
 */
enum { FX_POINTS=32, FX_STEP=523412 };
_Static_assert(FX_POINTS*FX_STEP < BLOCK && !(FX_STEP&3u), "bad sample coordinates");
static __attribute__((noinline,minsize)) u32 lab_snapshot(const u8 *job,const u32 *out,
                                                          u64 pa,u32 tag,u8 *previous)
{
    for (u32 at=BLOCK; at<IMAGE_BYTES; at+=5u*BLOCK) {
        if (!lab_still(job,out,pa,tag)) return FX_STOPPED;
        ProMemBlock b={pa+at,BLOCK,0};
        ProMemWindow w;
        if (!pro_mem_open(0,&b,BLOCK,21u,&w)) return FX_NOVIEW;
        unsigned ok=!(w.va&3u) && lab_still(job,out,pa,tag);
        if (ok) {
            const u8 *base=(const u8 *)(uintptr_t)w.va;
            for (unsigned j=0; j<FX_POINTS; ++j) *previous++=base[(j+1u)*FX_STEP];
        }
        pro_mem_close(0,&b,BLOCK,&w);
        if (!ok) return FX_STOPPED;
    }
    return 0;
}

/* Most neighbouring lumas in a photographic YYCbCr frame are close.
 * A broad alternating signal is reason to skip, never to guess another
 * packing. Also reject erased or stuck chroma planes. */
static u32 lab_check(const u8 *p,u32 len)
{
    u32 close=0, chroma=0, n=0;
    for (u32 j=0; j+4u<=len; j+=16388u) {
        n++;
        close+=(u32)(p[j]+40-p[j+1u])<=80u;
        chroma+=(p[j+2u]>3 && p[j+2u]<252 && p[j+3u]>3 && p[j+3u]<252);
    }
    return close*3u>=2u*n && chroma*4u>=n;
}

__attribute__((noinline,minsize)) static u32 lab_pass(const u8 *job,const u32 *out,u64 pa,u32 tag,
                                             u32 red,u32 bloom,u32 stamp,u32 date,const u8 *before)
{
    GfxpOptics *s = &g_gfxp_lab_light;
    PrintRect rect = {0,0,0};
    unsigned apply = red | bloom, wrote=0, printed=0, certain=0;
    unsigned print = stamp && date && lab_rect(job,&rect);
    if (!print && !apply) return date ? FX_SHAPE : FX_NODATE;
    /* Snapshot the geometry actually published by the DSP. Stage 102
     * accepts only this exact pitch and row count, including its padding. */
    if (image(out)!=pa) return FX_STOPPED;
    const u32 pitch=out[7], width=out[8]>>1, lines=out[9];
    const u32 total=pitch*lines;
    if (apply && gfxp_optics_begin(s,width,lines,pitch,
                    GFXP_OPTICS_YYCBCR,red,bloom)!=1) return FX_SHAPE;
    /* Pass 0 checks ALL views before making any writes. Always close the
     * current view before opening another; the owning task must not sleep. */
    for (u32 pass=0; pass<2; ++pass) {
        for (u32 at=0; at<total; at+=BLOCK) {
            u32 len = total-at < BLOCK ? total-at : BLOCK;
            if (!lab_still(job,out,pa,tag)) return wrote ? FX_PARTIAL:FX_STOPPED;
            ProMemBlock b = {pa+at,BLOCK,0};
            ProMemWindow w;
            if (!pro_mem_open(0,&b,BLOCK,21u,&w)) return wrote ? FX_PARTIAL:FX_NOVIEW;
            u8 *data=(u8 *)(uintptr_t)w.va;
            int ok = !(w.va&3u) && lab_still(job,out,pa,tag);
            if (ok && pass==0) {
                certain += lab_check(data,len);
                if (before && (at==BLOCK || at==6u*BLOCK || at==11u*BLOCK)) {
                    unsigned changed=0;
                    for (unsigned j=0; j<FX_POINTS; ++j)
                        changed+=before[j]!=data[(j+1u)*FX_STEP];
                    before+=FX_POINTS;
                    if (changed<4u) certain=0x80000000u;
                }
                if (apply) ok=gfxp_optics_scan(s,data,at,len)==1;
            } else if (ok) {
                if (apply) {
                    ok=gfxp_optics_apply(s,data,at,len)==1;
                    wrote |= s->changed;
                }
                if (ok && print) {
                    printed |= lab_print(&rect,data,at,len,date,stamp);
                    if (printed) wrote=1;
                }
            }
            pro_mem_close(0,&b,BLOCK,&w);
            if (!ok) return wrote ? FX_PARTIAL:FX_STOPPED;
        }
        if (!pass) {
            if (certain>>31) return FX_STOCK;
            if (certain < (before ? 14u : 10u)) return FX_ORDER;
            if (apply) {
                int need=gfxp_optics_finish(s);
                if (need<0) return FX_SHAPE;
                apply=(unsigned)need;
            }
            if (!apply && !print) return stamp && !date ? FX_NODATE : FX_DARK;
        }
    }
    if (apply && s->changed) return stamp && !printed ? FX_DATE_SKIP : FX_OK;
    if (printed) return FX_DATE;
    return apply ? FX_NO_CHANGE : FX_NODATE;
}

__attribute__((used,retain,noinline,minsize)) u32 gfxp_hdf_stage(void *frame, const u32 *a, const u32 *b, const u32 *out, u32 lut)
{
    u32 red=gfxp_lab_get(4u), bloom=gfxp_lab_get(5u), stamp=gfxp_lab_get(3u);
    if (!(red|bloom|stamp)) return gfxp_hdf_stock_stage(frame,a,b,out,lut);
    unsigned free=0;
    if (!__atomic_compare_exchange_n(&lab_record.lock,&free,1u,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) {
        gfxp_bb_note(GFXP_BB_PROCESS,4u,FX_BUSY);
        return gfxp_hdf_stock_stage(frame,a,b,out,lut);
    }
    u32 start=R32(0x0005C104u), source=0, date=0;
    FX_STORE(lab_record.result,FX_PENDING);
    /* The lock admits one writer. Publish the shot number and its actual
     * PROCESS/3 settings as a single word. Reserve sequence zero for idle. */
    u32 param=red|(bloom<<2)|(stamp<<4);
    u32 seq=(FX_LOAD(lab_record.last)&~255u)+256u;
    FX_STORE(lab_record.last,(seq ? seq : 256u)|param);
    gfxp_bb_note(GFXP_BB_PROCESS,3u,param);
    const u8 *job=(const u8 *)frame;
    u64 pa=image(out), left=image(a), right=image(b);
    unsigned tag=job ? (u32)job[0x2c]|((u32)job[0x2d]<<8) : 0u;

    u32 gate = !left ? 1u : !right ? 2u : !pa ? 3u :
        (overlaps(left,right) || overlaps(pa,left) || overlaps(pa,right)) ? 4u :
        lab_blocked(job,out,pa,tag);
    if (gate && gate<=3u)
        gfxp_bb_note(GFXP_BB_PROCESS,9u,image_fault(a)|(image_fault(b)<<8)|(image_fault(out)<<16));
    /* Do not expand the set of job fields touched on rejected inputs. */
    u32 info = !gate || gate>6u ? ((u32)job[0x5e6a]<<8)|((u32)job[0x906]<<16) :
               gate==6u ? (u32)job[0x906]<<16 : 0u;
    if (stamp && !gate) date=lab_calendar(&source);
    FX_STORE(lab_record.manual,source==2u);
    FX_STORE(lab_record.date,date);
    if (stamp) gfxp_bb_note(GFXP_BB_PROCESS,6u,source);
    u8 previous[FX_POINTS*3u];
    unsigned probe=0, zero=0;
    if (!gate) {
        tag |= info & 0xff0000u;
        tag |= (info & 0xff00u)<<16;
        if ((lut & (BLOCK-1u)) != TABLE_IN_BLOCK ||
            lut-(u32)pa < IMAGE_BYTES || lut-(u32)left < IMAGE_BYTES ||
            lut-(u32)right < IMAGE_BYTES) gate=11u;
        else if (!(info>>16)) {
            zero=1;
            probe=lab_snapshot(job,out,pa,tag,previous);
        }
    }
    u32 stock=gfxp_hdf_stock_stage(frame,a,b,out,lut);
    /* Reject any output overlapping the still-live gain table, including
     * the last partially occupied block. All three upper words are 1 by
     * image(); none crosses the next 4 GiB boundary. Recheck ownership
     * after the stock stage, even if the HDF option is off. */

    if (!gate && (image(a)!=left || image(b)!=right)) gate=12u;
    FX_STORE(lab_diag.stock,stock);
    FX_STORE(lab_diag.gate,gate);
    gfxp_bb_note(GFXP_BB_PROCESS,7u,stock);
    gfxp_bb_note(GFXP_BB_PROCESS,8u,info|gate);
    /* The numeric reply alone never establishes a new output.
     * Only a validated kind-zero job has the wider (0,1) reply set. */
    u32 status=(stock > zero) ? FX_STOCK :
        gate ? FX_SHAPE : probe ? probe :
        lab_pass(job,out,pa,tag,red,bloom,stamp,date,zero ? previous : 0);
    FX_STORE(lab_record.result,status);
    u32 elapsed=R32(0x0005C104u)-start;
    gfxp_bb_note(GFXP_BB_PROCESS,4u,status);
    gfxp_bb_note(GFXP_BB_PROCESS,5u,elapsed>65535u ? 65535u : elapsed);
    FX_STORE(lab_record.lock,0u);
    return stock;
}

#pragma clang attribute pop
