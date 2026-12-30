#include "gfxp_observe.h"
#define GFXP_HAS_TOUCH 1
#define GFXP_HAS_HDF 1
#define GFXP_HDF_CODES 8u
/* SPDX-License-Identifier: GPL-2.0-only
 * Included in the upstream native menu implementation. The I.Q. page and
 * popups live in the existing menu arena. No stock setting ID is stored.
 */
enum { GP_TOUCH, GP_HDF, GP_PANEL, GP_VIDEO, GP_LIB, GP_MOTION, GP_HUD,
       GP_DATE, GP_HALO, GP_BLOOM, GP_REPORT, GP_N };
enum { GP_PARENT = 0x34c, GP_BYTES = 5920, GP_LAB_ROW = 864, GP_LAB = 2096 };
enum { GP_AF_RESULT = 0x348, GP_PREVIEW_ROW = 0x349,
       GP_AF_INFO = 0x82c, GP_PREVIEW = 0x82d };
_Static_assert(PRO_SUBJ_ICON_DGRP_BASE + PRO_SUBJ_ROWS <= GP_AF_INFO &&
               GP_PREVIEW < FUJI_DISP_GRP_LIMIT, "Check result group allocation");
_Static_assert(PRO_DGRP_LAST < 0x80du && GP_PARENT + GP_LIB <= (int)AFOPT_PARENT,
               "New selectors overlap an upstream menu");
_Static_assert(0x81fu < (unsigned)AFOPT_FIRST && PRO_ITEM_VAL_LAST < GP_AF_RESULT,
               "Check upstream item assignments");
__attribute__((used)) uint8_t g_gfxp_tables[GP_BYTES] PRO_MENU_TABLES_SEC;
/* Personal cold start. 2 = AMBER LED, 3 = RED HALO HIGH. */
static uint8_t s_gfxp_values[GP_N] = {
    [GP_PANEL] = 1u, [GP_DATE] = 2u, [GP_HALO] = 3u
};
extern void gfxp_wall_changed(unsigned mode);
static const uint8_t k_gp_counts[GP_N] = { 4, 4, 3, 2, 15, 6, 5, 5, 4, 4, 5 };
static inline unsigned gp_info(unsigned group) {
    return group == GP_AF_INFO || group == GP_PREVIEW;
}
enum { GP_DIAG_COUNT = 16 };
extern unsigned gfxp_diag_value(unsigned key);
static inline unsigned gp_control_count(unsigned group) {
    return group == GP_PREVIEW ? 6u : GP_DIAG_COUNT;
}
static inline unsigned gp_control_row(uint16_t group, uint32_t item) {
    return gp_info(group) || (group == FUJI_DGRP_MENUCOM_ITEM &&
            (item == GP_AF_RESULT || item == GP_PREVIEW_ROW));
}
static __attribute__((noinline)) unsigned gp_index(unsigned group) {
    if (group >= 0x80du && group <= 0x80fu) return group - 0x80du;
    if (group == 0x81fu) return GP_VIDEO;
    if (group - GP_LAB < GP_N - GP_LIB) return group - GP_LAB + GP_LIB;
    return GP_N;
}
static __attribute__((noinline)) unsigned gp_get(unsigned i) {
    if (i >= GP_N || !k_gp_counts[i]) return 0u;
    unsigned value = __atomic_load_n(s_gfxp_values + i, __ATOMIC_ACQUIRE);
    return i == GP_PANEL && value == 0x80u ? 0u : value;
}
static inline unsigned gp_block(unsigned i, unsigned v) {
    if (i >= GP_N || v >= k_gp_counts[i]) return 3u;
    /* Movie guide rows are browsable like FX STATUS. */
    return 0u;
}
static inline unsigned gp_parent(unsigned v) {
    if (v == GP_AF_RESULT || v == GP_PREVIEW_ROW) return 1u;
    return (v >= GP_PARENT && v < GP_PARENT + GP_LIB) || v - GP_LAB_ROW < GP_N - GP_LIB;
}
static inline unsigned gp_store(unsigned i, unsigned v) {
    if (i == GP_REPORT || i == GP_VIDEO) return 1u;
    if (!gp_block(i, v)) {
#if GFXP_HAS_HDF
        extern void gfxp_hdf_reset_status(void);
        if (i == GP_HDF && gp_get(i) != v) gfxp_hdf_reset_status();
#endif
        unsigned changed = (i == GP_PANEL || (i >= GP_LIB && i <= GP_HUD)) && gp_get(i) != v;
        __atomic_store_n(s_gfxp_values + i, (uint8_t)((i == GP_PANEL && !v) ? 0x80u : v), __ATOMIC_RELEASE);
#if defined(__arm__) && !defined(PRO_CARD_SIM)
        if (changed) gfxp_wall_changed(gp_get(GP_PANEL));
        if (i==GP_DATE && v) {
            extern void gfxp_wall_date_start(void);
            gfxp_wall_date_start();
        }
#else
        (void)changed;
#endif
        if (i >= GP_LIB) gfxp_bb_note(GFXP_BB_MENU,8u,((GP_LAB + i - GP_LIB)<<8)|v);
        else gfxp_bb_menu(i == GP_VIDEO ? 0x81fu : 0x80du+i,v,8u);
    }
    return 1u; /* malformed requests never fall through to stock settings */
}
/* Keep these functions in both slots even in a menu-only test build. */
__attribute__((used,retain,noinline)) unsigned gfxp_touch_mode(void) { return gp_get(GP_TOUCH); }
__attribute__((used,retain,noinline)) unsigned gfxp_hdf_mode(void)   { return gp_get(GP_HDF); }
__attribute__((used,retain,noinline)) unsigned gfxp_panel_mode(void) { return gp_get(GP_PANEL); }
__attribute__((used,retain,noinline)) unsigned gfxp_video_mode(void) { return 0u; } /* Legacy 2880 marker only. */

#include "gfxp_blackbox.h"
enum { GP_STRENGTH_ROW=0x358, GP_DEHAZE_ROW=0x359,
       GP_DEHAZE_GROUP=0x82e, GP_STRENGTH_GROUP=0x82f };
_Static_assert((int)GP_PREVIEW < (int)GP_DEHAZE_GROUP &&
               GP_DEHAZE_GROUP+1 == GP_STRENGTH_GROUP && GP_STRENGTH_ROW+1 == GP_DEHAZE_ROW,
               "Check DEHAZE control allocation");
#if defined(__arm__)
extern int gfxp_xmp_dehaze(void);
/* Only the last four bytes before the NUL belong to the live reading.
 * The short AUTO token is interned and may be shared by unrelated rows. */
static __attribute__((noinline)) void gp_auto_label(void) {
    const volatile uint8_t *m = g_gfxp_tables;
    unsigned off = m[GP_BYTES-6] | ((unsigned)m[GP_BYTES-5] << 8);
    unsigned used = *(const volatile uint32_t *)&g_menu_str_used;
    if (!off || used > sizeof(g_menu_str_pool) || off + 14u > used) return;
    volatile char *p = g_menu_str_pool + off;
    if (p[0]!='X' || p[4]!='A' || p[8]!=' ' || p[13]) return;
    int v = gfxp_xmp_dehaze();
    unsigned n = v < 0 ? 0u-(unsigned)v : (unsigned)v;
    unsigned i = 13u;
    if (n > 100u) {
        while (i>9u) p[--i] = '-';
        return;
    }
    do {
        p[--i] = (char)('0' + n%10u);
        n /= 10u;
    } while (n);
    p[--i] = v < 0 ? '-' : v ? '+' : ' ';
    while (i>9u) p[--i] = ' ';
}
#endif
static inline unsigned gp_level_option(unsigned group, unsigned item) {
#if defined(__arm__)
    if (group == GP_DEHAZE_GROUP && item == 16u) gp_auto_label();
#endif
    return group == GP_DEHAZE_GROUP ? item-5u < 12u :
           group == GP_STRENGTH_GROUP && item < 5u;
}
static inline unsigned gp_level_current(unsigned item) {
    if (item < 5u) return gfxp_strength_get();
#if defined(__arm__)
    gp_auto_label();
#endif
    return 5u + gfxp_dehaze_get();
}
_Static_assert(AFOPT_PARENT + AFOPT_COUNT <= GP_STRENGTH_ROW && GP_PARENT + GP_LIB <= GP_STRENGTH_ROW &&
               (int)GP_PREVIEW < (int)GP_STRENGTH_GROUP && GP_STRENGTH_GROUP < FUJI_DISP_GRP_LIMIT &&
               AFOPT_FIRST + AFOPT_COUNT <= GP_STRENGTH_GROUP && GP_LIB == 4 && GP_N == 11, "Strength menu collision");
static inline unsigned gp_strength_row(uint16_t group, uint32_t item) {
    return (unsigned)group - GP_DEHAZE_GROUP < 2u ||
           (group == FUJI_DGRP_MENUCOM_ITEM && item - GP_STRENGTH_ROW < 2u);
}

/* SPDX-License-Identifier: GPL-2.0-only */
_Static_assert((int)GP_LAB_ROW > (int)GP_DEHAZE_ROW && (int)GP_LAB > (int)GP_STRENGTH_GROUP &&
               GP_LAB + (GP_N - GP_LIB) < FUJI_DISP_GRP_LIMIT, "Lab selectors overlap");
__attribute__((used,retain,noinline)) unsigned gfxp_lab_get(unsigned n)
{
    return n < 6u ? gp_get(GP_LIB + n) : 0u;
}

#if defined(__arm__)
extern unsigned gfxp_lab_shot(unsigned n);
extern unsigned gfxp_wall_status(void);
static void gp23_line(volatile char *p, const char *s)
{
    for (unsigned j=0; j<15u; j++) p[j] = *s ? *s++ : ' ';
}

uint32_t gfxp_wall_observe;
/* Bit zero enables the live copy. Compare the entire generation across frames. */
uint32_t gfxp_fx24_on;
extern uint32_t gfxp_fx24_frames;
static unsigned panel_trial;
static void gp23_update_report(void)
{
    const volatile uint8_t *m = g_gfxp_tables;
    unsigned off = m[GP_BYTES-4] | ((unsigned)m[GP_BYTES-3] << 8);
    unsigned used = *(const volatile uint32_t *)&g_menu_str_used;
    if (!off || used > sizeof(g_menu_str_pool) || off + 80u > used) return;
    volatile char *dst = g_menu_str_pool + off;
    if (dst[0]!='F' || dst[1]!='X' || dst[16]!='D' || dst[32]!='H' || dst[48]!='W') return;
    for (unsigned j=15u; j<80u; j+=16u) if (dst[j]) return;
    static const char * const status[] = {
        "FX WAIT", "FX WORKING", "FX RENDERED", "FX NO LIGHT", "FX STOCK ERROR",
        "FX UNSUPPORTED", "FX BUSY", "FX NO WINDOW", "FX NO DATE",
        "FX STOPPED", "FX PARTIAL", "FX DATE ONLY", "FX CHECK ORDER",
        "FX NO CHANGE", "FX DATE SKIP"
    };
    unsigned code = gfxp_lab_shot(0u), date = gfxp_lab_shot(1u);
    gp23_line(dst, code < sizeof(status)/sizeof(*status) ? status[code] : "FX CHECK LOG");
    for (unsigned k=0; k<8u; ++k) {
        dst[28u-k] = date ? (char)('0' + date%10u) : '-';
        date /= 10u;
    }
    /* Never attribute a result to today's sliders. Show the most recent
     * processing attempt and its captured settings, or SET before the first. */
    unsigned last = gfxp_lab_shot(3u);
    if (last >> 8) {
        unsigned number = (last >> 8) % 100u;
        gp23_line(dst+32,"H0 B0 D0 LAST00");
        dst[33] = (char)('0' + (last&3u));
        dst[36] = (char)('0' + ((last>>2)&3u));
        dst[39] = (char)('0' + ((last>>4)&7u));
        dst[45] = (char)('0' + number/10u);
        dst[46] = (char)('0' + number%10u);
    } else {
        dst[33] = (char)('0' + gp_get(GP_HALO));
        dst[36] = (char)('0' + gp_get(GP_BLOOM));
        dst[42] = (char)('0' + gp_get(GP_DATE));
    }
    unsigned w = gfxp_wall_status();
    gp23_line(dst+48, w==1 ? "WALL01  READY" : w==2 ? "WALL01  MISSING" :
                 w==3 ? "WALL01  SIZE" : w==4 ? "WALL01  FORMAT" :
                 w==5 ? "WALL01  IO ERR" : w==6 ? "WALL01  BUSY" : "WALL01  WAIT");
    if (w==1u) {
        if (gp_get(GP_PANEL)) {
            if (__atomic_load_n(&gfxp_wall_observe,__ATOMIC_ACQUIRE))
                gp23_line(dst+48,"WALL01  TAG ON");
            else if (panel_trial==GP_REPORT)
                gp23_line(dst+48,"WALL01  TAG OFF");
        } else if (panel_trial==GP_REPORT) gp23_line(dst+48,"WALL01  IMG OFF");
    }
    unsigned number=gp_get(GP_LIB)+1u;
    dst[52]=(char)('0'+number/10u);
    dst[53]=(char)('0'+number%10u);
    dst[30] = gfxp_lab_shot(2u) ? 'M' : 'A';

    unsigned live=__atomic_load_n(&gfxp_fx24_on,__ATOMIC_ACQUIRE)&1u;
    if (code>2u && code!=11u) {
        unsigned r=gfxp_lab_shot(4u), gate=gfxp_lab_shot(5u);
        gp23_line(dst+64,"R00000000 G00");
        for (unsigned j=0;j<8u;++j) {
            dst[72u-j]="0123456789ABCDEF"[r&15u];
            r>>=4;
        }
        dst[75]=(char)('0'+gate/10u);
        dst[76]=(char)('0'+gate%10u);
        /* Keep all eight result digits and both gate digits on errors. */
        dst[77]=live ? '+' : '-';
    } else if (!live) {
        gp23_line(dst+64,"LIVE FX OFF");
    } else if (!(gp_get(GP_DATE)|gp_get(GP_HALO)|gp_get(GP_BLOOM))) {
        gp23_line(dst+64,"LIVE ON NO FX");
    } else {
        unsigned n=__atomic_load_n(&gfxp_fx24_frames,__ATOMIC_ACQUIRE)%100u;
        gp23_line(dst+64,"LIVE FX ON 00");
        dst[75]=(char)('0'+n/10u);
        dst[76]=(char)('0'+n%10u);
    }
}
#else
#define gp23_update_report() ((void)0)
#endif
