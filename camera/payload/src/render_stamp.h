/* SPDX-License-Identifier: GPL-2.0-only
 * GFX PRO 0.23.00. Single-photo, integer YUV422 date imprint.
 * No clocks, storage, screen state, mapping or ownership decisions here. */
#ifndef GFXP_PHOTO_STAMP_H
#define GFXP_PHOTO_STAMP_H
#include <stdint.h>

enum { GFXP_STAMP_YUYV = 1, GFXP_STAMP_UYVY = 2, GFXP_STAMP_YYCBCR = 3 };
typedef struct {
    uint8_t *data;
    uint32_t bytes, stride;
    uint32_t frame_w, frame_h;
    uint32_t x, y, w, h;
    uint32_t format;
} GfxpStampTile;

static inline uint32_t gfxp_stamp_ymd(uint32_t year, uint32_t month, uint32_t day) {
    static const uint8_t days[] = {31,28,31,30,31,30,31,31,30,31,30,31};
    if (year < 2000 || year > 2099 || !month || month > 12 || !day ||
        day > days[month-1] + (uint32_t)(month == 2 && !(year & 3u))) return 0;
    return year * 10000 + month * 100 + day;
}

/* Input contract only: numeric local [year since 2000,month,day,hour,min,sec].
 * Do not call on an unconfirmed clock representation. */
static inline uint32_t gfxp_stamp_rtc_yy(const uint8_t dt6[6]) {
    if (!dt6 || dt6[3] > 23 || dt6[4] > 59 || dt6[5] > 59) return 0;
    return gfxp_stamp_ymd(2000u + dt6[0], dt6[1], dt6[2]);
}

/* Already bounded Exif DateTimeOriginal (tag 0x9003), including its zero. */
static inline uint32_t gfxp_stamp_exif(const uint8_t *value, uint32_t length) {
    if (!value || length != 20 || value[19] || value[10] != ' ') return 0;
    uint32_t v = 0, date = 0;
    for (uint32_t i = 0; i < 19; ++i) {
        if (i == 10) { date = v; v = 0; continue; }
        if (i == 4 || i == 7 || i == 13 || i == 16) {
            if (value[i] != ':') return 0;
        } else {
            uint32_t d = value[i] - (uint32_t)'0';
            if (d > 9) return 0;
            v = v*10 + d;
        }
    }
    if (v / 10000 > 23 || v / 100 % 100 > 59 || v % 100 > 59) return 0;
    return gfxp_stamp_ymd(date / 10000, date / 100 % 100, date % 100);
}

static inline uint8_t gfxp_stamp_blend(uint32_t old, uint32_t ink, uint32_t a) {
    return (uint8_t)((old * (256 - a) + ink * a + 128) >> 8);
}

/* origin is a byte offset into the tile's strided plane. UINT32_MAX denotes
 * a rectangular tile (all of its active pixels must be present). Otherwise
 * data[0] is the first byte at origin in a possibly mid-row frame span. */
static uint32_t gfxp_stamp_paint(const GfxpStampTile *t, uint32_t ymd,
                                  uint32_t style, uint32_t strength, uint32_t origin) {
    /* Each bit is one square cell, leftmost in bit 4. */
    static const uint8_t print[10][7] = {
        {14,17,19,21,25,17,14}, {4,12,4,4,4,4,14},
        {14,17,1,2,4,8,31},     {30,1,1,14,1,1,30},
        {2,6,10,18,31,2,2},     {31,16,16,30,1,17,14},
        {6,8,16,30,17,17,14},   {31,1,2,4,8,8,8},
        {14,17,17,14,17,17,14}, {14,17,17,15,1,2,12}
    };
    /* Top, upper verticals, middle, lower verticals, bottom. */
    static const uint8_t led[10][5] = {
        {14,17, 0,17,14}, { 0, 1, 0, 1, 0}, {14, 1,14,16,14},
        {14, 1,14, 1,14}, { 0,17,14, 1, 0}, {14,16,14, 1,14},
        {14,16,14,17,14}, {14, 1, 0, 1, 0}, {14,17,14,17,14},
        {14,17,14, 1,14}
    };
    static const uint8_t colors[5][3] = {
        {24,128,128}, {163,48,205}, {190,46,170}, {231,127,129}, {108,96,219}
    };
    static const uint8_t channel[3][4] = {
        {0,1,0,2}, {1,0,2,0}, {0,0,1,2}
    };
    if (!t || !t->data || !style || style > 4 || !strength || strength > 100 ||
        !gfxp_stamp_ymd(ymd / 10000, ymd / 100 % 100, ymd % 100)) return 0;
    const uint32_t fw = t->frame_w, fh = t->frame_h, pitch = t->stride;
    if (fw > 16384 || fh > 16384 || !t->w || !t->h ||
        t->x > fw || t->y > fh || t->w > fw - t->x || t->h > fh - t->y ||
        ((fw | t->w | t->x) & 1u) || pitch < 2*t->w || pitch > 65536 ||
        t->format < GFXP_STAMP_YUYV || t->format > GFXP_STAMP_YYCBCR) return 0;
    uint32_t end;
    if (origin == UINT32_MAX) {
        end = (t->h - 1)*pitch + t->w*2;
        if (t->bytes < end) return 0;
        origin = 0;
    } else {
        if (((origin | pitch | t->bytes) & 3u) || !t->bytes ||
            origin > fh*pitch || t->bytes > fh*pitch - origin) return 0;
        end = origin + t->bytes;
    }

    /* Even cell pitch keeps both luma samples and their chroma together.
     * Leave a 1/16 safe margin for the full-resolution photo border. */
    const uint32_t vertical = style == 4, dot = style == 1, seven = style == 2;
    const uint32_t unit = style == 3 ? 480u : vertical ? 408u : 352u;
    uint32_t s = ((fw < fh ? fw : fh) + unit) / (2*unit) * 2;
    if (!s) s = 2;
    const uint32_t rows = seven ? 9 : 7;
    const uint32_t right = (fw - fw/16u) & ~1u, bottom = fh - fh/16u;
    const uint32_t width = (vertical ? 5u : 55u)*s;
    const uint32_t height = (vertical ? 76u : rows)*s;
    const uint32_t shift = 2u + (s/8u)*2u;
    if (right < width || bottom < height || right + shift > fw || bottom + shift > fh ||
        right - width >= t->x + t->w || bottom - height >= t->y + t->h ||
        right + shift <= t->x || bottom + shift <= t->y ||
        origin >= (bottom + shift)*pitch ||
        (bottom - height)*pitch >= end + t->y*pitch) return 0;

    const uint32_t order = t->format - 1;
    uint32_t touched = 0;
    /* Paint the entire short shadow first. Every pixel pair sees the same
     * sequence of blends whether or not its neighbours share this span. */
    for (uint32_t pass = 0; pass < 2; ++pass) {
        const uint8_t *color = colors[pass ? style : 0];
        uint8_t ink[4];
        for (uint32_t k = 0; k < 4; ++k) ink[k] = color[channel[order][k]];
        const uint32_t a = (strength * 256u + 50u) / 100u >> (1u - pass);
        uint32_t digits = ymd, x = right + (pass ? 0 : shift);
        uint32_t y = bottom + (pass ? 0 : shift);
        for (uint32_t i = 0; i < 10; ++i) {
            const uint32_t sep = i == 2 || i == 5;
            const uint32_t digit = digits % 10u;
            if (!sep) digits /= 10u;
            uint32_t cols = sep && !vertical ? 3 : 5;
            uint32_t lines = sep && vertical ? 1 : rows;
            uint32_t left = x - cols*s, top = y - lines*s;
            if (vertical) y = top - 2*s;
            else x = left - s;
            for (uint32_t row = 0; row < lines; ++row) {
                uint32_t mask;
                if (sep) mask = row == (dot ? rows-1 : lines/2) ?
                                    (dot ? 2u : vertical ? 14u : 7u) : 0u;
                else if (seven) mask = led[digit][row/2 + (row%4 == 1)];
                else mask = print[digit][row];
                uint32_t cy = top + row*s;
                if (!mask || cy >= t->y + t->h || cy+s <= t->y) continue;
                for (uint32_t col = 0; col < cols; ++col) {
                    if (!(mask & (1u << (cols-1-col)))) continue;
                    uint32_t cx = left + col*s;
                    if (cx >= t->x+t->w || cx+s <= t->x) continue;
                    uint32_t x0 = cx < t->x ? t->x : cx;
                    uint32_t x1 = cx+s < t->x+t->w ? cx+s : t->x+t->w;
                    uint32_t y1 = cy+s < t->y+t->h ? cy+s : t->y+t->h;
                    for (uint32_t yy = cy < t->y ? t->y : cy; yy < y1; ++yy) {
                        uint32_t base = (yy - t->y)*pitch;
                        uint32_t start = base + (x0-t->x)*2;
                        uint32_t stop = base + (x1-t->x)*2;
                        if (start < origin) start = origin;
                        if (stop > end) stop = end;
                        for (uint32_t off = start; off < stop; off += 4) {
                            if (dot && s >= 6) {
                                int dx = (int)((off-base)/2 + t->x-cx)*2 + 2 - (int)s;
                                int dy = (int)(yy-cy)*2 + 1 - (int)s;
                                if ((uint32_t)(dx*dx + dy*dy) > s*s*3/4) continue;
                            }
                            uint8_t *pair = t->data + (off-origin);
                            for (uint32_t k = 0; k < 4; ++k)
                                pair[k] = gfxp_stamp_blend(pair[k], ink[k], a);
                            ++touched;
                        }
                    }
                }
            }
        }
    }
    return touched;
}

static inline uint32_t gfxp_stamp_draw(const GfxpStampTile *t, uint32_t ymd,
                                       uint32_t style, uint32_t strength) {
    return gfxp_stamp_paint(t, ymd, style, strength, UINT32_MAX);
}

static inline uint32_t gfxp_stamp_block(uint8_t *block, uint32_t offset, uint32_t length,
                                        uint32_t width, uint32_t height, uint32_t stride,
                                        uint32_t format, uint32_t ymd, uint32_t style,
                                        uint32_t strength) {
    const GfxpStampTile frame = {block, length, stride, width, height, 0, 0, width, height, format};
    if (offset == UINT32_MAX) return 0;
    return gfxp_stamp_paint(&frame, ymd, style, strength, offset);
}
#endif
