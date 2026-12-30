/* SPDX-License-Identifier: GPL-2.0-only
 * Included once by pro_toplcd_hud.c, after the upstream hook state.
 * TSK_DOTLCD handles the active choice on every normal frame.
 */
#if defined(__arm__)
extern unsigned gfxp_panel_mode(void);


/* SPDX-License-Identifier: GPL-2.0-only
 * File bytes are already in display order. One publisher (the existing card
 * worker); readers in shutdown and DOTLCD never wait or access the filesystem. */
#include "pro_room.h"
PRO_ROOM_SCRATCH static uint8_t gfxp_wall_file[8u + PRO_TOPLCD_FB_BYTES];
PRO_SHARED_STATE static uint32_t gfxp_wall_ready;
/* Initial load can be read in place. Replacements publish atomically. */
uint8_t *gfxp_wall_staging(void)
{
    return __atomic_load_n(&gfxp_wall_ready, __ATOMIC_ACQUIRE) ? 0 : gfxp_wall_file;
}

#include "wall_panel.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * The reader only owns the published surface during one memory copy. DOTLCD
 * never reads a card or waits. A failed read leaves the last valid file intact.
 * All state here fits in the established late shared section under its bound. */
#define GFXP_LATE23 __attribute__((section(".pro_late_state"),aligned(8)))
/* Split at a whole row so that both storage areas fit, including the
 * dedicated optical grid. No part of the screen aliases that grid. */
enum { WALL_LOCAL=38*96 };
static uint8_t wall_local[WALL_LOCAL];
GFXP_LATE23 static uint8_t wall_saved[PRO_TOPLCD_FB_BYTES-WALL_LOCAL];
GFXP_LATE23 static uint32_t wall_owner, wall_loaded, wall_is_movie;
extern unsigned gfxp_lab_get(unsigned n);
extern unsigned gfxp_wall_design(unsigned n);
extern void gfxp_wall_ack(void);
static int wall_take(void)
{
    uint32_t zero = 0;
    return __atomic_compare_exchange_n(&wall_owner, &zero, 1u, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED);
}
static void wall_release(void)
{
    __atomic_store_n(&wall_owner, 0u, __ATOMIC_RELEASE);
}
static unsigned wall_available(void)
{
    return __atomic_load_n(&gfxp_wall_ready, __ATOMIC_ACQUIRE) &&
           __atomic_load_n(&wall_loaded, __ATOMIC_ACQUIRE) == gfxp_lab_get(0u);
}
unsigned gfxp_wall_is_anim(void)
{
    return wall_available() && __atomic_load_n(&wall_is_movie, __ATOMIC_ACQUIRE);
}

/* Two adjacent parts, possibly supplied by different buffers. The first
 * published slot remains write-once unless the selected library slot changes. */
__attribute__((used,retain)) PRO_TLCD_NOINLINE
uint32_t gfxp_wall_parts(const uint8_t *head, uint32_t n, const uint8_t *tail, uint32_t len, unsigned slot)
{
    static const uint8_t tags[2][9] = { "GFXWALL1", "GFXANIM1" };
    if (!head || n < 8u || n > sizeof(gfxp_wall_file) || len != sizeof(gfxp_wall_file)-n ||
        (len && !tail) || slot >= 15u || slot != gfxp_lab_get(0u)) return 0u;
    unsigned anim = head[3] == 'A';
    for (unsigned i=0; i<8u; i++) if (head[i] != tags[anim][i]) return 0u;
    unsigned light=0, dark=0;
    for (unsigned i=8; i<sizeof(gfxp_wall_file); i++) {
        unsigned x = i<n ? head[i] : tail[i-n];
        light |= x;
        dark |= 255u - x;
    }
    if (!light || !dark) return 0u;
    if (!wall_take()) return 2u;
    if (slot != gfxp_lab_get(0u) || wall_available()) {
        wall_release();
        return 0u;
    }
    __atomic_store_n(&gfxp_wall_ready, 0u, __ATOMIC_RELEASE);
    for (unsigned i=0; i<sizeof(gfxp_wall_file); ++i)
        gfxp_wall_file[i] = i<n ? head[i] : tail[i-n];
    __atomic_store_n(&wall_is_movie, anim, __ATOMIC_RELEASE);
    __atomic_store_n(&wall_loaded, slot, __ATOMIC_RELEASE);
    __atomic_store_n(&gfxp_wall_ready, 1u, __ATOMIC_RELEASE);
    wall_release();
    return 1u;
}

__attribute__((used,retain)) PRO_TLCD_NOINLINE
uint32_t gfxp_wall_accept(const uint8_t *file, uint32_t len)
{
    return len == sizeof(gfxp_wall_file) && gfxp_wall_parts(file, len, 0, 0u, 0u) == 1u;
}

unsigned gfxp_wall_has(unsigned slot)
{
    return slot == gfxp_lab_get(0u) && wall_available();
}

static inline unsigned wall_ticks(void)
{
    return *(const volatile uint32_t *)(uintptr_t)0x0005C104u;
}

static unsigned wall_delay(unsigned speed)
{
    return speed==1u ? 200u : speed==2u ? 100u : 50u;
}

/* If GFXANIM1 is selected, each frame is 152 x 115, MSB first,
 * already rotated into the same display order as the full stills. */
PRO_TLCD_NO_NEON PRO_TLCD_NOINLINE static void wall_base(uint8_t *fb, unsigned mode, unsigned frame)
{
    const uint8_t *pixels = gfxp_wall_file+8u;
    uint8_t flip = mode == 2u ? 255u : 0u;
    if (!wall_is_movie) {
        for (unsigned i = 0; i<PRO_TOPLCD_FB_BYTES; ++i)
            fb[i] = pixels[i] ^ flip;
        return;
    }
    const uint8_t *src = pixels+(frame&3u)*2185u;
    for (unsigned y=0; y<115u; y++) {
        for (unsigned x=0; x<19u; x++) {
            unsigned a = (*src++) ^ flip;
            a = (a|(a<<4u)) & 0x0f0fu;
            a = (a|(a<<2u)) & 0x3333u;
            a = (a|(a<<1u)) & 0x5555u;
            a |= a<<1u;
            fb[38u] = *fb = (uint8_t)(a >> 8);
            fb[39u] = fb[1] = (uint8_t)a;
            fb += 2;
        }
        fb += 38;
    }
}

static inline void wall_spark(uint8_t *fb, unsigned x, unsigned y, unsigned r)
{
    for (unsigned i=0; i<=2u*r; i++) {
        unsigned xx=x+i-r, yy=y+i-r;
        if (xx<304u && y<230u) fb[8739u-y*38u-(xx>>3u)] ^= (uint8_t)(1u<<(xx&7u));
        if (i!=r && yy<230u && x<304u) fb[8739u-yy*38u-(x>>3u)] ^= (uint8_t)(1u<<(x&7u));
    }
}

static void wall_accent(uint8_t *fb, unsigned kind, unsigned time)
{
    if (kind==4u) {
        for (unsigned j=1u; j<43u; ++j) {
            unsigned r = j%3u;
            unsigned y = (j*173u+time*(r+1u)*3u)%230u;
            unsigned x = (j*43u+9u*j*j+((time/3u+j)%7u))%304u;
            wall_spark(fb,x,y,r);
        }
    } else if (kind==5u) {
        /* A small trail circulating along the perimeter; never covers the
         * centre of the photo. */
        for (unsigned j=0; j<9u; ++j) {
            unsigned d = (time*13u+1012u-j*7u)%1012u;
            unsigned x = d<290u ? 7u+d : d<506u ? 297u : d<796u ? 803u-d : 7u;
            unsigned y = d<290u ? 7u : d<506u ? d-283u : d<796u ? 223u : 1019u-d;
            wall_spark(fb,x,y,4u-(j>>1u));
        }
    }
}

_Static_assert(PRO_TOPLCD_WIDTH == 304u && PRO_TOPLCD_HEIGHT == 230u &&
               PRO_TOPLCD_STRIDE == 38u && (sizeof(gfxp_wall_file) - 8u) == PRO_TOPLCD_FB_BYTES,
               "GFX PRO panel geometry");

/* SPDX-License-Identifier: GPL-2.0-only
 * TSK_DOTLCD is the sole owner after publication. A menu selection is
 * sampled once per frame, including any final normal frames at shutdown.
 * State 3 means keep stock until an image is published. */
#include "gfxp_blackbox.h"
extern void gfxp_wall_note(uint32_t stage, uint32_t value);
PRO_SHARED_STATE static uint32_t wall_seen, wall_result;

/* SPDX-License-Identifier: GPL-2.0-only
 * Only DOTLCD writes the framebuffer. Keep the ordinary reversible exchange
 * in live view. At shutdown, a subsequent stock polarity refresh can read the
 * same surface without running our normal-frame handler again. */
#include "pro_soft_sleep.h"
PRO_SHARED_STATE static uint32_t wall_ending;
extern uint32_t gfxp_wall_request(void);

static unsigned wall_choice(void)
{
    unsigned mode = gfxp_panel_mode();
    return (mode == 1u || mode == 2u) &&
        wall_available() ? mode : 0u;
}

static unsigned wall_down(void)
{
    /* Same physical switch and UI transitions as gfxp_bb_exit(). */
    unsigned current = *(const volatile uint8_t *)(uintptr_t)PRO_SS_FW_UI_MODE_ADDR;
    unsigned next = *(const volatile uint8_t *)(uintptr_t)0x01CBFC9Bu;
    return *(const volatile uint8_t *)(uintptr_t)PRO_SS_FW_REASON_KEY_PWR_FLAG_ADDR ||
        current == 14u || current == 15u || next == 14u || next == 15u;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * A live optical witness, previewed at FX STATUS > WALL. BACK cancels.
 * No reliance on retained memory. The badge is painted solely on the
 * DOTLCD-owned output, never on the source image or saved stock surface. */
extern uint32_t gfxp_wall_observe;
/* SPDX-License-Identifier: GPL-2.0-only */
static uint32_t wall_rect, wall_tail;
/* Only DOTLCD accesses the pixels under wall_owner. Invalidate on every
 * explicit re-selection. No pointers into scratch survive a closing flush. */
static uint8_t still26[PRO_TOPLCD_FB_BYTES];
static uint32_t saved26, parameter26;
static unsigned held26(unsigned mode) {
    return mode && __atomic_load_n(&saved26,__ATOMIC_ACQUIRE)==mode &&
        __atomic_load_n(&wall_ending,__ATOMIC_ACQUIRE)==mode;
}
enum { WR_NONE, WR_ERROR, WR_CALL, WR_HOLD, WR_DENIED, WR_SENT };
enum { WT_IDLE, WT_D7, WT_D8, WT_SENT, WT_F7, WT_R7, WT_AGAIN, WT_DENIED, WT_MISS, WT_UI };

/* A third glyph qualifies a submission. A normal F7 or R7 has no suffix:
 * the respective post returned zero. Never infer delivery from the post.
 * An observed frame still cannot identify the sender of a coalesced draw. */
/* TAG only. Count decorated submissions, not deliveries. Never write a
 * scheduling latch. The display task alone advances this diagnostic byte.
 * The post-return K copy is drawn only after a successful, owned flush.
 * Sample rectangle state again there, including entry during that flush. */
static uint8_t wall_u_tag;
PRO_ROOM_CODE PRO_TLCD_NO_NEON static char wall_u_suffix(unsigned stage, unsigned path, char suffix)
{
    if (path != 1u) return suffix;
    unsigned c = __atomic_load_n(&wall_u_tag,__ATOMIC_RELAXED);
    if (stage=='F' && suffix=='U') {
        c = !c ? 'U' : c=='U' ? '2' : '3';
        __atomic_store_n(&wall_u_tag,c,__ATOMIC_RELAXED);
        return (char)c;
    }
    if (stage=='K' && c)
        return __atomic_load_n(&wall_rect,__ATOMIC_ACQUIRE) ? 'R' : (char)c;
    return suffix;
}

PRO_TLCD_NOINLINE static void wall_badge(unsigned mode, unsigned path, char stage, unsigned rect)
{
    if (!__atomic_load_n(&gfxp_wall_observe, __ATOMIC_ACQUIRE)) return;
    P23Surface s = {(uint8_t *)(uintptr_t)PRO_TOPLCD_FB_ADDR, mode==2u ? 255u : 0u};
    char suffix = 0;
    if (stage=='D') {
        unsigned t = __atomic_load_n(&wall_tail,__ATOMIC_ACQUIRE);
        if (rect>=WR_CALL) stage='R';
        else if (path==1u && t>=WT_SENT) stage='F';
        /* E = rectangle failed, P = pending, N = no post, X = refused.
         * A/Z = the distinct late-polarity post was accepted/refused. */
        suffix = "\0EPNX"[rect];
        if (!suffix && path==1u) {
            if (t==WT_AGAIN) suffix='A';
            if (t==WT_UI) suffix='U';
            if (t==WT_F7 && !rect) suffix='B';
            if (t==WT_DENIED) suffix='Z';
            if (t==WT_MISS && !rect) suffix='X';
        }
    }
    if (stage!='L' && __atomic_load_n(&parameter26,__ATOMIC_ACQUIRE)) {
        stage='P';
        suffix=held26(mode) ? 'C' : 0;
    }
    char label[4] = {stage,(char)('6'+path),wall_u_suffix(stage,path,suffix),0};
    for (unsigned y=12u; y<36u; ++y) p23_span(&s,y,12u,59u,s.paper);
    p23_type(&s,36u,17u,label,2u);
}

static unsigned wall_may_post(void)
{
    return *(const volatile uint8_t *)(uintptr_t)PRO_SS_FW_UI_MODE_ADDR != 15u &&
           *(const volatile uint8_t *)(uintptr_t)0x01CBFC9Bu != 15u;
}

/* An explicit choice always supersedes a previous power transition, even
 * when the new choice is OFF. No waiting or cross-task drawing. */
void gfxp_wall_resume(void)
{
    __atomic_store_n(&saved26,0u,__ATOMIC_RELEASE);
    __atomic_store_n(&parameter26,0u,__ATOMIC_RELEASE);
    __atomic_store_n(&wall_u_tag,0u,__ATOMIC_RELAXED);
    __atomic_store_n(&wall_tail, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&wall_rect, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&wall_ending, 0u, __ATOMIC_RELEASE);
}

static inline unsigned wall_pin(void)
{
    return __atomic_load_n(&wall_ending, __ATOMIC_ACQUIRE);
}

/* SPDX-License-Identifier: GPL-2.0-only
 * A completed F7 can precede the first actual UI power-off event.
 * Allow exactly one late claim shared by normal power-off and the display
 * task's late init / invert / polarity updates. Neither ordinary 7 nor a
 * timer can rearm it. No drawing on the UI task or changes to stock power. */
PRO_ROOM_CODE PRO_TLCD_NO_NEON static void wall_post_tail(unsigned mode, unsigned rect,
                                                          unsigned step, unsigned next)
{
    if (!wall_may_post() || wall_choice()!=mode) return;
    unsigned idle=0u;
    (void)__atomic_compare_exchange_n(&wall_ending,&idle,mode,0,
                                       __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
    if (wall_pin()!=mode || __atomic_load_n(&wall_rect,__ATOMIC_ACQUIRE)!=rect) return;
    if (!__atomic_compare_exchange_n(&wall_tail,&step,next,0,
                                     __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return;
    if (gfxp_wall_request()) {
        unsigned err = next==WT_SENT ? WT_MISS : WT_DENIED;
        (void)__atomic_compare_exchange_n(&wall_tail,&next,err,0,__ATOMIC_RELEASE,__ATOMIC_RELAXED);
    }
}

PRO_TLCD_NOINLINE static void wall_follow(unsigned route, unsigned mode, unsigned rect)
{
    unsigned t = __atomic_load_n(&wall_tail,__ATOMIC_ACQUIRE);
    unsigned next;
    if (rect<WR_CALL && (route==1u || route==2u) && t<=WT_D8) {
        next = route; /* route 1/2 matches WT_D7/WT_D8 */
        if (t && t!=next) return wall_post_tail(mode,rect,t,WT_SENT);
    } else if (route==1u && rect==WR_SENT && t<=WT_F7) {
        next = WT_R7;  /* A rectangle can arrive before the D7/D8 pair. */
    } else if (route==1u && rect==WR_NONE && t==WT_SENT) {
        next = WT_F7;
    } else if (route!=1u &&
               ((t==WT_F7 && rect==WR_NONE) || (t==WT_R7 && rect==WR_SENT))) {
        return wall_post_tail(mode,rect,t,WT_AGAIN);
    } else return;
    (void)__atomic_compare_exchange_n(&wall_tail,&t,next,0,__ATOMIC_RELEASE,__ATOMIC_RELAXED);
}

/* UI task only. Do not treat key 6, key-up, or sleep as power-down.
 * The forced cutoff gets no additional message. DOTLCD still processes
 * any frames already scheduled by the camera. */
__attribute__((used,retain,noinline)) void gfxp_wall_switch(uint32_t event)
{
    if (event != PRO_SS_EVT_KEY_POWER_ALT && !wall_down()) return;
    unsigned mode = wall_choice();
    uint32_t idle = 0u;
    if (!mode) return;
    if (__atomic_compare_exchange_n(&wall_ending, &idle, mode, 0,
                                     __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
        if (wall_may_post()) (void)gfxp_wall_request();
    } else if (idle==mode &&
               *(const volatile uint8_t *)(uintptr_t)PRO_SS_FW_UI_MODE_ADDR==PRO_SS_UI_MODE_POWOFF &&
               __atomic_load_n(&wall_tail,__ATOMIC_ACQUIRE)==WT_F7) {
        wall_post_tail(mode,WR_NONE,WT_F7,WT_UI);
    }
}

/* Always use the unmodified cached pixels. In particular, never invert the
 * previous frame in place: multiple shutdown refreshes must be identical. */
PRO_TLCD_NO_NEON PRO_TLCD_NOINLINE static void wall_keep(unsigned mode)
{
    uint8_t *fb = (uint8_t *)(uintptr_t)PRO_TOPLCD_FB_ADDR;
    if (held26(mode)) {
        for (unsigned i=0;i<PRO_TOPLCD_FB_BYTES;i++) fb[i]=still26[i];
    } else {
        wall_base(fb, mode, 0u);
        if (wall_pin()==mode) {
            for (unsigned i=0;i<PRO_TOPLCD_FB_BYTES;i++) still26[i]=fb[i];
            __atomic_store_n(&saved26,mode,__ATOMIC_RELEASE);
        }
    }
}

/* Observe the parameter renderer's own submit separately from the
 * rectangular clear. Keep the arguments, callback, result and single
 * queue operation. The producer must never touch DOTLCD pixels. */
__attribute__((used,retain,noinline)) PRO_TLCD_NO_NEON
uint32_t gfxp_panel_submit26(uint32_t flag, uint32_t cb)
{
    if (wall_pin() || wall_down()) {
        uint32_t pin = wall_pin(), idle = 0u;
        if (!pin && (pin=wall_choice()))
            (void)__atomic_compare_exchange_n(&wall_ending,&idle,pin,0,
                                             __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
        if (pin && wall_pin()==pin) __atomic_store_n(&parameter26,1u,__ATOMIC_RELEASE);
    }
    typedef uint32_t (*queue26)(uint32_t,uint32_t);
    return ((queue26)(uintptr_t)0x0124bef0u)(flag,cb);
}

PRO_TLCD_NO_NEON static unsigned wall_frame(void)
{
    gfxp_wall_ack();
    unsigned mode = gfxp_panel_mode();
    unsigned pinned = __atomic_load_n(&wall_ending, __ATOMIC_ACQUIRE);
    if (pinned == 1u || pinned == 2u) mode = pinned;
    if (mode > 2u) mode = 0u;
    if (mode) {
        if (!wall_take()) return 0u;
        if (!held26(mode) && !wall_available()) { wall_release(); mode = 3u; }
    }
    if (wall_seen != mode + 1u) {
        wall_seen = mode + 1u;
        wall_result = 0u;
        gfxp_wall_note(4u, mode);
    }
    return mode == 3u ? 0u : mode;
}

/* SPDX-License-Identifier: GPL-2.0-only */
PRO_TLCD_NO_NEON PRO_TLCD_NOINLINE static void wall_begin(unsigned mode, unsigned closing)
{
    uint8_t *fb = (uint8_t *)(uintptr_t)PRO_TOPLCD_FB_ADDR;
    for (unsigned i = 0; i<WALL_LOCAL; ++i) wall_local[i]=fb[i];
    for (unsigned i=WALL_LOCAL; i<PRO_TOPLCD_FB_BYTES; ++i) wall_saved[i-WALL_LOCAL]=fb[i];
    if (closing) {
        wall_keep(mode);
        return;
    }
    unsigned motion = gfxp_lab_get(1u), style = gfxp_lab_get(2u);
    unsigned tick = wall_ticks();
    unsigned frame = motion>=1u && motion<=3u ? tick / wall_delay(motion) : 0u;
    wall_base(fb, mode, frame);
    wall_accent(fb, motion, tick/50u);
    if (style) {
        unsigned layout = style==1u ? 0x4b01u : style==2u ? 0xc322u : gfxp_wall_design(style-3u);
        gfxp_panel_draw(fb,mode,layout&3u,(layout>>4u)&3u,layout>>8u);
    }
}
PRO_TLCD_NO_NEON PRO_TLCD_NOINLINE static void wall_end(void)
{
    uint8_t *fb = (uint8_t *)(uintptr_t)PRO_TOPLCD_FB_ADDR;
    for (unsigned i = 0; i<WALL_LOCAL; ++i) fb[i]=wall_local[i];
    for (unsigned i=WALL_LOCAL; i<PRO_TOPLCD_FB_BYTES; ++i) fb[i]=wall_saved[i-WALL_LOCAL];
}

#endif
