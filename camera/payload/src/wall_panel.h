/* SPDX-License-Identifier: GPL-2.0-only
 * Included by pro_toplcd_hud.c after gfxp_panel.h. No queue, cache or I/O.
 * The caller owns an already composited 304 x 230 display frame.
 */
#ifndef GFXP_PANEL23_H
#define GFXP_PANEL23_H
#if defined(__arm__)
#include "lut_look.h"
#include "pro_hil_bridge.h"

_Static_assert(PRO_TOPLCD_WIDTH == 304u && PRO_TOPLCD_HEIGHT == 230u &&
               PRO_TOPLCD_STRIDE == 38u, "panel geometry");
PRO_TLCD_NOINLINE static const uint8_t *tlcd_glyph_for(char);

typedef struct {
    uint8_t *fb;
    unsigned paper; /* 0 or 255 */
} P23Surface;

typedef struct {
    uint32_t choice, source, strength, haze;
} P23Look;

/* The display's last byte holds the first eight upright pixels, LSB first. */
static inline uint8_t *p23_row(const P23Surface *s, unsigned y) {
    return s->fb + (229u-y)*38u;
}

static inline void p23_dot(const P23Surface *s, unsigned x, unsigned y) {
    uint8_t *p = p23_row(s,y) + (37u-(x>>3));
    uint8_t bit = (uint8_t)(1u<<(x&7u));
    *p = (uint8_t)((*p & ~bit) | (bit & ~s->paper));
}

/* Inclusive upright scan line. Keep surrounding wallpaper, also when the
 * two ends are in the same byte. x and y are bounded by the layouts below. */
PRO_TLCD_NOINLINE static void p23_span(const P23Surface *s, unsigned y,
                                        unsigned left, unsigned right, unsigned fill) {
    uint8_t *row = p23_row(s,y);
    unsigned i = 37u-(right>>3), last = 37u-(left>>3);
    unsigned mask = 255u >> (7u-(right&7u));
    if (i != last) {
        row[i] = (uint8_t)((row[i] & ~mask) | (fill & mask));
        while (++i < last) row[i] = (uint8_t)fill;
        mask = 255u;
    }
    mask &= 255u << (left&7u);
    row[i] = (uint8_t)((row[i] & ~mask) | (fill & mask));
}

/* The existing small HUD glyphs avoid a ROM lookup and a second font. */
PRO_TLCD_NOINLINE static void p23_type(const P23Surface *s, unsigned cx, unsigned y,
                                        const char *text, unsigned scale) {
    unsigned n = 0;
    while (text[n]) ++n;
    if (n > 5u) scale = 1u;
    unsigned left = cx - ((6u*n-1u)*scale)/2u;
    for (unsigned i = 0; i < n; ++i, left += 6u*scale) {
        const uint8_t *col = tlcd_glyph_for(text[i]);
        for (unsigned x = 0; x < 5u; ++x) {
            for (unsigned bits = col[x], row = y; bits; bits >>= 1u, row += scale) {
                if (!(bits&1u)) continue;
                unsigned at = left + x*scale;
                p23_dot(s,at,row);
                if (scale == 2u) {
                    p23_dot(s,at+1u,row);
                    p23_dot(s,at,row+1u);
                    p23_dot(s,at+1u,row+1u);
                }
            }
        }
    }
}

/* 60 positions, radius 33, zero at noon. The marker is absent for unknown
 * or categorical readings. No trig, floating point or full-screen scratch. */
static inline int p23_sin(unsigned pos) {
    static const uint8_t quarter[16] = {0,3,7,10,13,16,19,22,25,27,29,30,31,32,33,33};
    unsigned t = pos % 30u;
    int radius = quarter[t <= 15u ? t : 30u-t];
    return (pos/30u)&1u ? -radius : radius;
}

PRO_TLCD_NOINLINE static void p23_dial(const P23Surface *s, unsigned x,
                                       unsigned y, unsigned mark) {
    static const uint8_t chord[36] = {
        35,35,35,35,35,35,34,34,34,34,34,33,33,32,32,32,31,31,
        30,29,29,28,27,26,25,24,23,22,21,20,18,16,14,12,8,0
    };
    for (int dy = -35; dy <= 35; ++dy) {
        unsigned d = (unsigned)(dy < 0 ? -dy : dy), w = chord[d];
        p23_span(s,y+dy,x-w,x+w,~s->paper);
        if (d < 34u) {
            w = chord[d+1u]-1u;
            p23_span(s,y+dy,x-w,x+w,s->paper);
        }
    }
    for (unsigned i = 0; i < 60u; i += 3u) {
        int a = p23_sin(i), b = -p23_sin(i+15u);
        p23_dot(s,x+a*32/33,y+b*32/33);
        if (!(i%15u)) p23_dot(s,x+a*30/33,y+b*30/33);
    }
    if (mark < 60u) {
        x += p23_sin(mark);
        y -= p23_sin(mark+15u);
        for (int i = -1; i <= 1; ++i) p23_span(s,y+i,x-1u,x+1u,~s->paper);
    }
}

static inline void p23_pair(char *p, unsigned v) {
    p[0] = (char)('0'+v/10u);
    p[1] = (char)('0'+v%10u);
}

/* Inputs are bounded by the formatter: at most six digits plus a terminator. */
PRO_TLCD_NOINLINE static const char *p23_number(char *buf, unsigned v,
                                                char sign, unsigned percent) {
    char *p = buf+7;
    *p = 0;
    if (percent) *--p = '%';
    do { *--p = (char)('0'+v%10u); v /= 10u; } while (v);
    if (sign) *--p = sign;
    return p;
}

/* All inputs are existing read-only application sources. Never use the HUD
 * host demonstration telemetry (aperture, shutter, sample ISO, etc.). */
PRO_TLCD_NOINLINE static const char *p23_value(unsigned id, const P23Look *look,
                                 char *buf, unsigned *mark, const char **title) {
    static const char labels[8][7] = {"MODE","ISO","FOCUS","LUT","MIX","HAZE","BATT","UP M:S"};
    const volatile uint8_t *info = (const volatile uint8_t *)(uintptr_t)0x01C97EB8u;
    *title = labels[id];
    *mark = 61u;  /* 0..60 = gauge, 0..59 = seconds, 61 = no mark */
    if (id <= 2u) {
        /* pro_picture.c, replay_picture.py, gfxp_touch.inc. */
        unsigned mode = info[0];
        if (mode == 44u) return id == 0u ? "MOV" : "--";
        if ((mode-33u) > 3u) return "--";
        if (id == 0u) {
            buf[0] = "PSAM"[mode-33u]; buf[1] = 0;
            return buf;
        }
        if (id == 2u) {
            unsigned af = info[0x6au];
            if (!af) return "MF";
            if (af == 2u) return "AF-S";
            return af <= 8u ? "AF" : "--";
        }
        unsigned iso = info[0x78u];
        if (!iso) return "AUTO";
        /* Fixed sensitivity selector, never an AUTO exposure estimate. */
        static const uint16_t fixed[] = {100,125,160,200,250,320,400,500,640,
            800,1000,1250,1600,2000,2500,3200,4000,5000,6400,8000,10000,
            12800,25600,51200};
        if (iso < 11u || iso > 35u) return "--";
        *mark = ((iso-11u)*5u+1u)/2u;
        return p23_number(buf,iso == 35u ? 102400u : fixed[iso-11u],0,0);
    }
    if (id <= 5u) {
        unsigned v = look->choice;
        if (v > 13u || v == 3u) return "--";
        if (id == 3u) {
            static const char names[][6] = {"OFF","LV","ALL","--","POR","GOLD",
                "CINE","V3","FUJI","MY","RA","FC","W+"};
            return v == 13u ? "Y25" : names[v];
        }
        if (!v) return "OFF";
        if (v != look->source && !(v >= 4u && v <= 8u && v+50u == look->source))
            return "--";
        if (id == 4u) {
            if (look->strength > 4u) return "--";
            *mark = 15u*look->strength;
            return p23_number(buf,50u+25u*look->strength,0,1);
        }
        if (look->haze > 10u) return look->haze == 11u ? "AUTO" : "--";
        *mark = 6u*look->haze;
        unsigned h = look->haze*20u;
        return h < 100u ? p23_number(buf,100u-h,'-',0) :
                          p23_number(buf,h-100u,h == 100u ? 0 : '+',0);
    }
    if (id == 6u) {
        /* Keep the live HUD's validity and active-slot checks. */
        const volatile uint8_t *ctx = (const volatile uint8_t *)(uintptr_t)PRO_TOPLCD_BATT_CTX_ADDR;
        unsigned slot = ctx[PRO_TOPLCD_BATT_SLOT_OFF];
        if (slot > 1u || !*(const volatile uint8_t *)(uintptr_t)PRO_TOPLCD_USBC_VALID_ADDR ||
            !*(const volatile uint8_t *)(uintptr_t)PRO_TOPLCD_BATT_PRESENT_ADDR ||
            ctx[PRO_TOPLCD_BATT_STS_OFF+16u*slot] == PRO_TOPLCD_BATT_STS_AC) return "--";
        unsigned percent = *(const volatile uint32_t *)(ctx+PRO_TOPLCD_BATT_PCT_OFF);
        if (percent > 100u) return "--";
        *mark = (percent*3u+2u)/5u;
        return p23_number(buf,percent,0,1);
    }
    /* Monotonic 10 ms stock tick, not a wall clock or a recording timer. */
    unsigned seconds = *(const volatile uint32_t *)(uintptr_t)PRO_HIL_HW_TICK10MS_ADDR / 100u;
    *mark = seconds%60u;
    unsigned t = seconds;
    if (t >= 3600u) {
        t /= 60u;
        *title = "UP H:M";
        if (t >= 6000u) {
            *title = "UP H";
            return p23_number(buf,t/60u,0,0);
        }
    }
    p23_pair(buf,t/60u); buf[2] = ':'; p23_pair(buf+3,t%60u); buf[5] = 0;
    return buf;
}

PRO_TLCD_NOINLINE static void gfxp_panel_draw(uint8_t *fb, unsigned mode, unsigned style,
                                               unsigned position, unsigned mask) {
    if (!fb || mode-1u > 1u || style-1u > 1u || position > 2u || !mask || mask > 255u) return;
    P23Look look;
    if (mask & 56u) {
        unsigned epoch = gfxp_look_serial();
        look.choice = gfxp_diag_look(0u);
        look.source = gfxp_diag_look(1u);
        look.strength = gfxp_strength_get();
        look.haze = gfxp_dehaze_get();
        if (epoch != gfxp_look_serial() || look.source != gfxp_diag_look(1u) ||
            look.choice != gfxp_diag_look(0u)) look.choice = 100u;
    }
    unsigned count = 0;
    for (unsigned v = mask; v; v &= v-1u) ++count;
    unsigned step = style == 1u ? 40u : 76u;
    unsigned first = count <= 4u ? count : (count+1u)/2u;
    unsigned height = (count <= 4u ? 1u : 2u)*step;
    unsigned y = position == 0u ? 226u-height : position == 1u ? 4u : (230u-height)/2u;
    P23Surface s = {fb,mode == 2u ? 255u : 0u};
    unsigned inrow = first, col = 0;
    for (unsigned id = 0; id < 8u; ++id) {
        if (!(mask & (1u<<id))) continue;
        if (col == first) { col = 0; inrow = count-first; y += step; }
        unsigned x = 152u - 38u*(inrow-1u) + col*76u;
        char buf[8];
        unsigned mark;
        const char *title;
        const char *value = p23_value(id,&look,buf,&mark,&title);
        if (style == 2u) {
            if (id != 7u && mark <= 60u) mark = (40u+(mark*2u+1u)/3u)%60u;
            p23_dial(&s,x,y+38u,mark);
            p23_type(&s,x,y+23u,title,1u);
            p23_type(&s,x,y+34u,value,2u);
        } else {
            for (unsigned i = 2; i < 38u; ++i) {
                unsigned inset = (i == 2u || i == 37u) ? 3u : 1u;
                p23_span(&s,y+i,x-38u+inset,x+37u-inset,s.paper);
            }
            p23_type(&s,x,y+6u,title,1u);
            p23_type(&s,x,y+17u,value,2u);
            if (mark && mark <= 60u)
                p23_span(&s,y+34u,x-30u,x-31u+mark,~s.paper);
        }
        ++col;
    }
}
#endif
#endif
