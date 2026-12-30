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
       FX_NOVIEW, FX_NODATE, FX_STOPPED, FX_PARTIAL, FX_DATE, FX_ORDER };
/* Dedicated zeroed, writable area in the established application table
 * segment. It has no pointers and is not shared with an actual menu. */
__attribute__((used, section(".pro_menu_tables"), aligned(8))) GfxpOptics g_gfxp_lab_light;
_Static_assert(sizeof(GfxpOptics)<=22000,"optical workspace");
__attribute__((section(".pro_late_state"), aligned(8)))
static struct { u32 lock, result, date, manual; } lab_record;
#define FX_LOAD(x) __atomic_load_n(&(x), __ATOMIC_ACQUIRE)
#define FX_STORE(x,v) __atomic_store_n(&(x), (v), __ATOMIC_RELEASE)
__attribute__((used,retain,noinline)) unsigned gfxp_lab_shot(unsigned n)
{
    return n==1u ? FX_LOAD(lab_record.date) :
           n==2u ? FX_LOAD(lab_record.manual) : FX_LOAD(lab_record.result);
}

/* Use the local six-byte calendar interface already used by timecode.
 * Dates are either explicitly selected or checked as civil dates. */
static u32 lab_calendar(u32 *source)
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
static u32 lab_still(const u8 *job, const u32 *dest, u64 pa, unsigned tag)
{
    if (!job || !pa || !tag || tag>0x7fffu || image(dest)!=pa ||
        job[0x906]!=2u || ((u32)job[0x2c]|((u32)job[0x2d]<<8))!=tag ||
        !job[0x5e6a] || (s8)job[0x5e6a] < -5 || (s8)job[0x5e6a]>5) return 0u;
    unsigned next=R8(0x01CBFC9Bu);
    return R8(0x01CBFC98u)==3u && (!next || next==4u) &&
        !R8(0x01C97EBCu) && !R8(0x0399B348u) &&
        !(R32(0x01CBF518u)&0x04000000u) &&
        !(R32(0x01CBF4D8u)&8u) && !R8(0x01CC0036u);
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

__attribute__((noinline)) static u32 lab_pass(const u8 *job,const u32 *out,u64 pa,u32 tag,
                                             u32 red,u32 bloom,u32 stamp,u32 date)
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
                if (apply) ok=gfxp_optics_scan(s,data,at,len)==1;
            } else if (ok) {
                if (apply) {
                    ok=gfxp_optics_apply(s,data,at,len)==1;
                    if (ok) wrote=1;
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
            if (certain < 10u) return FX_ORDER;
            if (apply) {
                int need=gfxp_optics_finish(s);
                if (need<0) return FX_SHAPE;
                apply=(unsigned)need;
            }
            if (!apply && !print) return stamp && !date ? FX_NODATE : FX_DARK;
        }
    }
    if (stamp && !printed) return apply ? FX_PARTIAL : FX_NODATE;
    return apply ? FX_OK : FX_DATE;
}

__attribute__((used,retain,noinline)) u32 gfxp_hdf_stage(void *frame, const u32 *a, const u32 *b, const u32 *out, u32 lut)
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
    gfxp_bb_note(GFXP_BB_PROCESS,3u,red|(bloom<<2)|(stamp<<4));
    const u8 *job=(const u8 *)frame;
    u64 pa=image(out), left=image(a), right=image(b);
    unsigned tag=job ? (u32)job[0x2c]|((u32)job[0x2d]<<8) : 0u;
    unsigned safe=left && right && pa && !overlaps(left,right) && !overlaps(pa,left) &&
                  !overlaps(pa,right) && lab_still(job,out,pa,tag);
    if (stamp && safe) date=lab_calendar(&source);
    FX_STORE(lab_record.manual,source==2u);
    FX_STORE(lab_record.date,date);
    if (stamp) gfxp_bb_note(GFXP_BB_PROCESS,6u,source);
    u32 stock=gfxp_hdf_stock_stage(frame,a,b,out,lut);
    /* Reject any output overlapping the still-live gain table, including
     * the last partially occupied block. All three upper words are 1 by
     * image(); none crosses the next 4 GiB boundary. Recheck ownership
     * after the stock stage, even if the HDF option is off. */
    if (safe) {
        safe = (lut & (BLOCK-1u)) == TABLE_IN_BLOCK &&
               lut-(u32)pa >= IMAGE_BYTES && lut-(u32)left >= IMAGE_BYTES &&
               lut-(u32)right >= IMAGE_BYTES && image(a)==left && image(b)==right;
    }
    u32 status=stock ? FX_STOCK : !safe ? FX_SHAPE :
        lab_pass(job,out,pa,tag,red,bloom,stamp,date);
    FX_STORE(lab_record.result,status);
    u32 elapsed=R32(0x0005C104u)-start;
    gfxp_bb_note(GFXP_BB_PROCESS,4u,status);
    gfxp_bb_note(GFXP_BB_PROCESS,5u,elapsed>65535u ? 65535u : elapsed);
    FX_STORE(lab_record.lock,0u);
    return stock;
}
