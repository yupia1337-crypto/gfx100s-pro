/* SPDX-License-Identifier: GPL-2.0-only
 * 0.26.01 black-box sequence, 0.09.00 columns. No I/O from observers. No pointers in event data.
 * GP photo notifications still use the existing gfxp_capture_event.h.
 */
#ifndef GFXP_BLACKBOX_H
#define GFXP_BLACKBOX_H
#include <stdint.h>

#define GFXP_BB_UNKNOWN UINT32_MAX
#define GFXP_BB_VERSION "0.26.03"
#define GFXP_LOG_ROOT "A:\\GFXLOG\\"
#define GFXP_BB_PAGE "A:\\GFXBOX\\BB000001.CSV"
#define GFXP_BB_MARKER "GFXPRO-BLACKBOX-0.09.00\n"
#define GFXP_BB_COLUMNS "version,origin,session,block,count,seq,tick10,kind,a,b,lost\r\n"

enum {
    GFXP_BB_START = 1,       /* B: first row of a RAM session, a=b=0 */
    GFXP_BB_ACTIVE = 2,      /* A: first observation of an active app */
    GFXP_BB_POWER_REQ = 3,   /* A: power-off request observed */
    GFXP_BB_EXIT_STAGE = 4,  /* A: observed exit checkpoint, not physical off */
    GFXP_BB_MENU = 5,
    GFXP_BB_FILTER = 6,
    GFXP_BB_LUT = 7,
    GFXP_BB_FOCUS = 8,
    GFXP_BB_SHUTTER = 9,
    GFXP_BB_PROCESS = 10,
    GFXP_BB_SAVE = 11,
    GFXP_BB_STORAGE = 12,
    GFXP_BB_BEAT = 13,       /* B: bounded idle heartbeat */
    GFXP_BB_PRIOR = 14,      /* B: inspected older block in a, outcome in b */
    GFXP_BB_GP_REF = 15,     /* A: a = accepted GP sequence; same tick10 */
    GFXP_BB_PAGE_END = 16,   /* B: page footer only, never an exit */
    GFXP_BB_VIDEO = 17,      /* 2880 request only. Forwarding != recording. */
    GFXP_BB_DOWN = 19, /* touch mode, initial guard */
    GFXP_BB_WALL = 18        /* read, selection, request, normal frame, return */
};

enum {
    GFXP_BB_PRIOR_NONE = 0,
    GFXP_BB_PRIOR_ACTIVE = 1,
    GFXP_BB_PRIOR_REQUEST = 2,
    GFXP_BB_PRIOR_EXIT = 3,
    GFXP_BB_PRIOR_UNKNOWN = 4
};

typedef struct {
    uint32_t tick10;  /* existing monotonic 10 ms tick, modulo 2^32 */
    uint32_t kind;    /* fixed kind above */
    uint32_t a;
    uint32_t b;
} GfxpBlackboxEvent;
_Static_assert(sizeof(GfxpBlackboxEvent)==16, "black-box event ABI changed");

/* B implements this. 1 = copied to RAM, 0 = rejected. Never wait or retain. */
uint32_t gfxp_blackbox_enqueue(const GfxpBlackboxEvent *event);
/* Read-only RAM snapshot. WAIT, SAVED, OFF, FULL, ERR, STOP = 0..5. */
uint32_t gfxp_bb_status(void);
#endif
