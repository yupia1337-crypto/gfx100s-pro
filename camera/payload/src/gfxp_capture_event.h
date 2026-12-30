/* SPDX-License-Identifier: GPL-2.0-only
 * GFX PRO 0.08.00 capture event ABI. A writer copies all fields before return.
 * One confirmed component of a still, never a claim that a whole pair exists.
 * Menu observations are sampled AFTER the stock save, not image metadata.
 */
#ifndef GFXP_CAPTURE_EVENT_H
#define GFXP_CAPTURE_EVENT_H
#include <stdint.h>
#define GFXP_CAPTURE_UNKNOWN UINT32_MAX
/* BB 11/9. No actual names, prefix bytes or media identifiers in BB. */
enum { GP_CONFLICT=1, GP_NO_DRIVE, GP_NO_STEM, GP_NO_ROUTE, GP_WRONG_ROUTE,
       GP_BAD_NAME, GP_LOCAL_PAIR };
enum { GFXP_CAPTURE_JPG=1, GFXP_CAPTURE_RAF=2 };
enum { GFXP_CAPTURE_LUT_OFF=0, GFXP_CAPTURE_LUT_SD=1, GFXP_CAPTURE_LUT_RAM=2 };
typedef struct {
    uint32_t seq;         /* one-based event number in this RAM session */
    uint32_t tick10;      /* stock monotonic 10 ms ticks at save return, modulo 2^32 */
    uint32_t folder;      /* DCF numeric directory, 100..999 */
    uint32_t number;      /* DCF number, 1..9999 */
    uint32_t kind;        /* first confirmed component, JPG=1 or RAF=2 */
    uint32_t route;       /* stock route 0=A, 1=B, 2=AB, 3=RAF A/JPG B */
    uint32_t lut;         /* 0=off, 1=display, 2=stills+display, 4..9=slots */
    uint32_t lut_source;  /* 0=off, 1=SD, 2=RAM, otherwise unknown */
    uint32_t film;        /* 0=no extension film (stock ID unknown), 32..37=extension ID */
    uint32_t touch;       /* 0=off, 1=test, 2=shot. Menu only, not trigger source */
    uint32_t hdf;         /* 0=off, 1=low, 2=standard, 3=high. Not LAST HDF */
    uint32_t dropped;     /* cumulative observations lost before this submission */
    char filename[13];    /* safe 8.3 stock basename with extension, or empty */
} GfxpCaptureEvent;
_Static_assert(sizeof(GfxpCaptureEvent)==64, "GFX PRO capture ABI changed");
/* Nonblocking. Return 1 after copying or 0 if full/unavailable. No pointer retention. */
uint32_t gfxp_capture_enqueue(const GfxpCaptureEvent *event);
#endif
