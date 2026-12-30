/* SPDX-License-Identifier: GPL-2.0-only
 * GFX PRO 0.23.01 - two-pass, image-relative highlight diffusion.
 * Only active samples of the supplied packed 4:2:2 window are accessed.
 * No pointers survive a call. See contract.md for ownership and sequencing.
 */
#ifndef GFXP_OPTICS_H
#define GFXP_OPTICS_H
#include <stdint.h>

enum {
    GFXP_OPTICS_YUYV = 0, GFXP_OPTICS_UYVY = 1, GFXP_OPTICS_YYCBCR = 2,
    GFXP_OPTICS_NODES = 97 * 73
};

typedef struct {
    unsigned width, stride, bytes, order, red, bloom;
    unsigned phase, cursor, shift, nx, ny, lit;
    uint16_t light[GFXP_OPTICS_NODES];
#ifndef GFXP_OPTICS_FINE
    uint8_t narrow[GFXP_OPTICS_NODES];
#define GFXP_OPTICS_FINE(x) ((x)->narrow)
#endif
    uint8_t changed;
} GfxpOptics;

static int gfxp_optics_fail(GfxpOptics *s) {
    if (s) s->phase = 0;
    return -1;
}

static int gfxp_optics_begin(GfxpOptics *s, unsigned width, unsigned height,
                             unsigned stride, unsigned order, unsigned halation, unsigned bloom) {
    if (!s || !width || width > 12288u || (width & 1u) || !height || height > 9216u ||
        stride < 2u * width || stride > 65536u || (stride & 3u) ||
        order > GFXP_OPTICS_YYCBCR || halation > 3u || bloom > 3u)
        return gfxp_optics_fail(s);
    s->width = width;
    s->stride = stride;
    s->bytes = stride * height;
    s->order = order;
    s->red = halation;
    s->bloom = bloom;
    s->phase = 1;
    s->cursor = s->lit = 0;
    s->changed = 0;
    unsigned k = 4;
    while (width > (96u << k) || height > (72u << k)) ++k;
    s->shift = k;
    s->nx = ((width - 1u) >> k) + 2u;
    s->ny = ((height - 1u) >> k) + 2u;
    for (unsigned i = 0; i < s->nx * s->ny; ++i) s->light[i] = 0;
    return 1;
}

static int gfxp_optics_window(const GfxpOptics *s, unsigned phase, const uint8_t *p,
                              unsigned offset, unsigned length) {
    return s && s->phase == phase && p && length && length <= (1u << 24) &&
           !(length & 3u) && offset == s->cursor && length <= s->bytes - offset;
}

static void gfxp_optics_add(uint16_t *dst, unsigned value) {
    unsigned n = *dst + ((value + 16u) >> 5);
    *dst = (uint16_t)(n > 65535u ? 65535u : n);
}

/* A fixed 16 x 16 sample lattice per cell. Deposit excess light at four
 * vertices so a moving lamp never jumps to a neighbouring cell centre.
 * The two outer vertices also cover partial cells at the frame margins. */
static int gfxp_optics_scan(GfxpOptics *s, const uint8_t *block, unsigned offset,
                            unsigned length) {
    if (!gfxp_optics_window(s, 1, block, offset, length)) return gfxp_optics_fail(s);
    unsigned k = s->shift, step = 1u << (k - 4u);
    unsigned end = offset + length, y = offset / s->stride;
    unsigned y0 = s->order & 1u, packed = s->order >> 1;
    s->cursor = end;
    if (!(s->red | s->bloom)) return 1;
    y = (y + step - 1u) & ~(step - 1u);
    for (unsigned start = y * s->stride; start < end; start += step * s->stride, y += step) {
        unsigned left = start < offset ? (offset - start) / 2u : 0u;
        unsigned right = (end - start) / 2u;
        if (right > s->width) right = s->width;
        unsigned fy = (y >> (k - 4u)) & 15u;
        for (unsigned x = (left + step - 1u) & ~(step - 1u); x < right; x += step) {
            /* YYCbCr puts odd lumas one byte earlier than YUYV. */
            unsigned v = block[start + 2u*x - offset + y0 - (x & packed)];
            if (v <= 207u) continue;
            unsigned hot = v < 239u ? v - 207u : 32u;
            unsigned fx = (x >> (k - 4u)) & 15u;
            uint16_t *p = s->light + (y >> k) * s->nx + (x >> k);
            gfxp_optics_add(p, hot * (16u-fx) * (16u-fy));
            gfxp_optics_add(p+1, hot * fx * (16u-fy));
            gfxp_optics_add(p+s->nx, hot * (16u-fx) * fy);
            gfxp_optics_add(p+s->nx+1, hot * fx * fy);
            s->lit = 1;
        }
    }
    return 1;
}

/* A separable three-tap diffusion. Keep the original left tap as we
 * advance to avoid a second image or even an extra line buffer. */
static void gfxp_optics_blur(uint16_t *p, unsigned count, unsigned step, unsigned div) {
    unsigned a = *p;
    while (count--) {
        unsigned b = *p, c = count ? p[step] : b;
        *p = (uint16_t)((a + b * ((1u << div) - 2u) + c + (1u << (div-1u))) >> div);
        a = b;
        if (count) p += step;
    }
}

/* Q2 Y gain. A small early shoulder preserves tiny light sources after
 * diffusion; most of the range remains available for extended highlights.
 * Both terms vanish at zero, and the sum is below 70 * level. */
static unsigned gfxp_optics_gain(unsigned v, unsigned level) {
    unsigned x = level * v;
    return (60u*x)/(v+8192u) + (10u*x)/(v+64u);
}

static int gfxp_optics_finish(GfxpOptics *s) {
    if (!s || s->phase != 1u || s->cursor != s->bytes) return gfxp_optics_fail(s);
    s->phase = 0;
    if (!s->lit) return 0;
    unsigned n = s->nx * s->ny;
    for (unsigned pass = 0; pass < (s->bloom ? 4u : 1u); ++pass) {
        unsigned div = pass ? 2u : 3u;
        for (unsigned i = 0; i < n; i += s->nx)
            gfxp_optics_blur(s->light+i, s->nx, 1u, div);
        for (unsigned i = 0; i < s->nx; ++i)
            gfxp_optics_blur(s->light+i, s->ny, s->nx, div);
        /* The red layer keeps the narrower kernel; bloom diffuses further.
         * A shoulder bounds energy in dense sources without clipping lamps. */
        if (!pass) for (unsigned i = 0; i < n; ++i)
            GFXP_OPTICS_FINE(s)[i] = (uint8_t)gfxp_optics_gain(s->light[i],s->red);
    }
    for (unsigned i = 0; i < n; ++i)
        s->light[i] = (uint16_t)gfxp_optics_gain(s->light[i],s->bloom);
    s->cursor = 0;
    s->phase = 2;
    return 1;
}

static int gfxp_optics_lerp(unsigned a, unsigned b, unsigned f, unsigned k) {
    return (int)((a * ((1u << k) - f) + b*f + (1u << (k-1u))) >> k);
}

/* Finish only an active part of a row. Restart the interpolation from
 * the true image coordinate when a window splits the row mid-cell. */
static unsigned gfxp_optics_row(const GfxpOptics *s, uint8_t *row, unsigned left,
                                unsigned right, unsigned y) {
    unsigned changed = 0;
    unsigned k = s->shift, cell = 1u << k, fy = y & (cell-1u);
    unsigned y0 = s->order & 1u, packed = s->order >> 1, n = s->nx;
    unsigned y1 = y0 + 2u - packed, u = 1u - y0 + packed, v = 3u - y0;
    for (unsigned x = left; x < right;) {
        unsigned i = (y >> k)*n + (x >> k), fx = x & (cell-1u);
        unsigned stop = x + cell - fx;
        if (stop > right) stop = right;
        const uint8_t *r = GFXP_OPTICS_FINE(s) + i;
        const uint16_t *b = s->light + i;
        int r0 = gfxp_optics_lerp(r[0],r[n],fy,k), r1 = gfxp_optics_lerp(r[1],r[n+1],fy,k);
        int b0 = gfxp_optics_lerp(b[0],b[n],fy,k), b1 = gfxp_optics_lerp(b[1],b[n+1],fy,k);
        if (!(r0 | r1 | b0 | b1)) { x = stop; continue; }
        int dr = r1-r0, db = b1-b0;
        int red = (r0 << k) + dr*(int)fx, glow = (b0 << k) + db*(int)fx;
        uint8_t *p = row + 2u*(x-left);
        for (; x < stop; x+=2, p+=4, red+=2*dr, glow+=2*db) {
            unsigned a = p[y0], c = p[y1], peak = a > c ? a : c;
            /* Protect both lumas of a shared chroma pair. A bright core
             * receives no dye, and bloom alone never writes chroma. */
            if (peak >= 208u) continue;
            unsigned mask = peak < 80u ? 128u : 208u - peak;
            unsigned h = ((unsigned)red * mask + (256u<<k)) >> (k+9u);
            unsigned l = ((unsigned)glow * mask + (256u<<k)) >> (k+9u);
            unsigned lift = h;
            if (s->red == 3u) {
                /* 0.23.08. Shape the interpolated, narrow image, not the
                 * lattice vertices. This keeps tiny lamps between nodes.
                 * Smoothstep in Q18, from 25 to 89 in the Q2 exposure.
                 * Keep a low tail and a sloping shoulder above the knee. */
                unsigned q = ((unsigned)red + (1u << (k-1u))) >> k;
                unsigned t = q <= 25u ? 0u : q >= 89u ? 64u : q - 25u;
                unsigned curve = t * t * (192u - 2u*t);
                /* Give pin lights a visible tail without raising black. */
                if (q < 48u) q += (q * (48u-q) + 16u) >> 5;
                q += ((242u - (q >> 1)) * curve + 131072u) >> 18;
                /* Full dye below Y32; fade into the untouched lamp core.
                 * White spill is independent. Near the source, add a
                 * small amber shoulder to the red dye. At q <= 337,
                 * h <= 84, lift <= 112 and bloom <= 48. At Y80 lift
                 * is <= 76; the combined lift falls off above Y80. */
                unsigned shade = peak < 32u ? 176u : 208u - peak;
                h = (q * shade + 352u) / 704u;
                lift = h + ((h * h + 128u) >> 8);
            }
            if (!(h | l)) continue;
            p[y0] = (uint8_t)(a + lift + l);
            p[y1] = (uint8_t)(c + lift + l);
            changed = 1;
            if (h) {
                unsigned cb = p[u], cr = p[v]+h;
                p[u] = (uint8_t)(cb < h/2u ? 0u : cb-h/2u);
                p[v] = (uint8_t)(cr > 255u ? 255u : cr);
            }
        }
    }
    return changed;
}

static int gfxp_optics_apply(GfxpOptics *s, uint8_t *block, unsigned offset, unsigned length) {
    if (!gfxp_optics_window(s, 2, block, offset, length)) return gfxp_optics_fail(s);
    unsigned changed = 0;
    unsigned y = offset / s->stride, end = offset + length;
    for (unsigned start = y*s->stride; start < end; start += s->stride, ++y) {
        unsigned pos = start < offset ? offset : start;
        unsigned left = (pos-start)/2u, right = (end-start)/2u;
        if (right > s->width) right = s->width;
        if (left < right) changed |= gfxp_optics_row(s, block+(pos-offset), left, right, y);
    }
    /* Reduce once per window. A sampled highlight alone is not a write. */
    s->changed |= changed;
    s->cursor = end;
    if (end == s->bytes) s->phase = 0;
    return 1;
}
#endif
