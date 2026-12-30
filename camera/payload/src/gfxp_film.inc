#include "gfxp_observe.h"
#include "lut_look.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * Film Simulation 0x20..0x22. Adapted from pro_hw_lut_rawconv.c
 * Passive live grade plus the confirmed card projection when stage 8
 * is unavailable. Modes 1..3 are reserved for live menu trials.
 */
extern unsigned gfxp_preview_status(void);
extern unsigned gfxp_preview_level(void);
extern void gfxp_preview_hit(unsigned tag, unsigned written);
extern uint32_t gfxp_block_mode(const uint8_t *cfg, uint32_t stage_bit);
extern const uint16_t *gfxp_block_cube(void);

/* The LUT has red fastest, 16 samples per axis, RGB12 and padding.
 * Approximate its neutral ramp with 3x31 knots and its middle-volume
 * colour response with a bounded 3x3 matrix. This is not a full 3D LUT. */
static __attribute__((minsize,noinline)) int gfxp_cube_matrix(int16_t *m, const uint16_t *cube) {
    for (unsigned r=0; r<3u; ++r) {
        int32_t sum=0, v[3];
        for (unsigned c=0; c<3u; ++c) {
            unsigned step = 3u << (4u*c);
            v[c] = cube[(8u*273u+step)*4u+r] - cube[(8u*273u-step)*4u+r];
            sum += v[c];
        }
        if (sum < 256) return 0;
        int32_t residual=1024;
        for (unsigned c=0; c<3u; ++c) {
            int32_t w = (v[c]*1024)/sum;
            if (w < -1024 || w > 2048) return 0;
            m[r*3u+c]=(int16_t)w;
            residual -= w;
        }
        m[r*4u] += residual;
    }
    return 1;
}

#include "pro_room.h"
static const uint16_t gfxp_grade_axis[3][3][16] PRO_ROOM_DATA = {{{32, 225, 434, 691, 996, 1349, 1718, 2072, 2377, 2666, 2923, 3180, 3421, 3645, 3870, 4095}, {96, 385, 691, 980, 1269, 1526, 1783, 2039, 2280, 2537, 2794, 3051, 3308, 3565, 3822, 4095}, {145, 466, 771, 1060, 1317, 1526, 1718, 1911, 2120, 2345, 2602, 2891, 3196, 3501, 3806, 4095}}, {{0, 161, 321, 530, 787, 1108, 1493, 1895, 2296, 2666, 2987, 3260, 3501, 3710, 3902, 4095}, {0, 145, 321, 546, 803, 1108, 1445, 1799, 2168, 2521, 2858, 3164, 3437, 3677, 3886, 4095}, {16, 257, 498, 739, 996, 1269, 1558, 1863, 2184, 2505, 2826, 3131, 3404, 3645, 3870, 4095}}, {{273, 578, 883, 1188, 1493, 1783, 2056, 2312, 2569, 2810, 3051, 3276, 3501, 3710, 3902, 4095}, {177, 434, 707, 980, 1253, 1526, 1799, 2056, 2312, 2569, 2826, 3083, 3340, 3597, 3854, 4095}, {96, 289, 482, 691, 915, 1156, 1413, 1686, 1975, 2264, 2553, 2842, 3148, 3453, 3774, 4095}}};
static const int16_t gfxp_grade_matrix[3][9] PRO_ROOM_DATA = {{1026, 12, -14, 24, 1004, -4, -8, 60, 972}, {1036, -8, -4, -4, 1034, -6, -4, -10, 1038}, {980, 64, -20, 54, 990, -20, 20, 102, 902}};
static __attribute__((minsize,noinline)) int32_t gfxp_grade_knot(const uint16_t *a, unsigned stride, unsigned x) {
    unsigned f=x*15u, k=f/16383u;
    f-=k*16383u;
    a+=stride*k;
    uint32_t b=k<15u ? a[stride] : *a;
    return (int32_t)((*a*(16383u-f)+b*f+2047u)/4095u);
}

static uint32_t gfxp_film_index(const uint8_t *cfg, uint32_t stage_bit) {
    if (!cfg || cfg[0x142] || pro_hdr_still_cfg(cfg)) return 0u;
    uint32_t film = gfxp_block_mode(cfg, stage_bit);
    return film <= 4u ? film : 0u;
}

static __attribute__((minsize,noinline)) void gfxp_film_ccm(uint8_t *out, const uint8_t *cfg) {
    uint32_t mode = gfxp_film_index(cfg, 1u);
    if (!out || out[0] != 1u) return;
    int16_t approximate[9];
    const int16_t *m;
    if (!mode) return;
    if (mode <= 3u) {
        if (!(gfxp_preview_status() & 256u)) return;
        m = gfxp_grade_matrix[mode - 1u];
    }
    else {
        const uint16_t *cube = gfxp_block_cube();
        if (!cube || !gfxp_cube_matrix(approximate,cube)) return;
        m = approximate;
    }
    int32_t scale = mode <= 3u ? (int32_t)gfxp_preview_level() + 2 : 4;
    int16_t *stock = (int16_t *)(void *)(out + 2u);
    int16_t next[9];
    for (unsigned r = 0; r < 3; ++r) {
        int32_t delta = 0;
        for (unsigned c = 0; c < 3; ++c) {
            unsigned i = 3u*r+c;
            int32_t v = 0;
            for (unsigned k = 0; k < 3; ++k) v += m[3u*r+k] * stock[3u*k+c];
            v = (v + 512) >> 10;
            v = stock[i] + (((v - stock[i])*scale + 2) >> 2);
            if (v < -4096 || v > 4095) return;
            next[i] = (int16_t)v;
            delta += stock[i] - v;
        }
        /* Preserve each original row sum, including DR gain and WB. */
        int32_t d = next[r*4u] + delta;
        if (d < -4096 || d > 4095) return;
        next[r*4u] = (int16_t)d;
    }
    for (unsigned i = 0; i < 9; ++i) stock[i] = next[i];
    if (mode <= 3u) gfxp_preview_hit(mode, 2u);
    gfxp_bb_note(GFXP_BB_FILTER,6u,mode);
}

static __attribute__((minsize,noinline)) void gfxp_film_tone(const uint8_t *cfg, uint8_t *out) {
    uint32_t mode = gfxp_film_index(cfg, 2u);
    if (!mode || !out) return;
    const uint16_t *cube = mode == 4u ? gfxp_block_cube() : 0;
    if (mode == 4u && !cube) return;
    int32_t scale = cube ? 4 : (int32_t)gfxp_preview_level() + 2;
    /* A applies the same green-derived tone to all three channels.
     * B uses the individual RGB axes and the constrained colour matrix. */
    unsigned rgb = cube || (gfxp_preview_status() & 256u);
    uint16_t *knots = (uint16_t *)(void *)out;
    for (unsigned i = 0; i < 93; ++i) if (knots[i] > 16383u) return;
    for (unsigned i = 0; i < 93; ++i) {
        int32_t x = knots[i];
        unsigned c = rgb ? i/31u : 1u;
        const uint16_t *row = cube ? cube+c : gfxp_grade_axis[mode-1u][c];
        int32_t v = gfxp_grade_knot(row, cube ? 4u*273u : 1u, (unsigned)x);
        v = x + (((v - x)*scale + 2) >> 2);
        if (i % 31u && v < knots[i-1u]) v = knots[i-1u];
        knots[i] = (uint16_t)(v < 0 ? 0 : v > 16383 ? 16383 : v);
    }
    if (mode <= 3u) gfxp_preview_hit(mode, 1u);
    gfxp_bb_note(GFXP_BB_FILTER,7u,mode);
}
