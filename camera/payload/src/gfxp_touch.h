/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFXP_TOUCH_H
#define GFXP_TOUCH_H
#include <stdint.h>
#include "pro_display_touch_60hz.h"
#include "pro_shoot_gate.h"

/* TSK_UI owns this state. A tap alone starts observation, never a release.
 * proof identifies the moved AF box at the tap, for this contact only. */
enum { TC_IDLE, TC_WAIT, TC_SEARCH, TC_READY, TC_RELEASE };
enum { TC_NONE, TC_TAP, TC_SEEK, TC_UNPROVEN, TC_CANCEL, TC_TIMEOUT,
       TC_STALE, TC_REPEAT, TC_BLOCKED, TC_MATCH, TC_SENT, TC_OBSERVED };
enum { TC_DEADLINE = 120, TC_QUIET = 50, TC_BEGIN = 30 }; /* 10 ms ticks */
typedef struct {
    uint32_t tick, mode, af, safe, proof, direct;
} TcSample;
typedef struct {
    uint32_t phase, contact, start, mode, proof, last, guarded, rejected;
} TcState;

static __attribute__((noinline)) unsigned tc_end(TcState *s, uint32_t now, unsigned reason) {
    s->phase = TC_IDLE;
    s->proof = 0;
    s->guarded = 1;
    s->last = now;
    return reason;
}

/* pro_stack_series.c keys() and pro_shoot_gate.c sg_series_leaves():
 * 14/15 report media presence until removal. Neither edge is a held key.
 * Keep modifiers other than release, unknown IDs and nonzero subcodes.
 * A media event still reaches tc_receive(), cancelling any observation. */
static inline unsigned tc_key_edge(uint32_t event, uint32_t sub) {
    return event < 0x1000u && (event & 255u) &&
           (sub || (event & ~(uint32_t)SG_REL) - 14u >= 2u);
}

/* Only the ordinary redraws identified in pro_touch_passes may carry
 * observations. Unknown events, including input and media changes, cancel. */
static inline unsigned tc_receive(TcState *s, TcSample a, uint32_t ev, uint32_t contact) {
    if (s->phase == TC_RELEASE) return TC_NONE;
    if (ev == PRO_EV_TP_GESTURE_TAP) {
        if (s->phase || (s->guarded && (s->contact == contact || s->rejected == contact ||
                                        a.tick - s->last < TC_QUIET))) {
            /* A second tap cancels the first. A replay of either contact
             * must not start a fresh observation when the quiet period ends. */
            if (contact && contact != s->contact) s->rejected = contact;
            return tc_end(s, a.tick, TC_REPEAT);
        }
        s->rejected = 0;
        s->contact = contact;
        if (!a.safe) return tc_end(s, a.tick, TC_BLOCKED);
        if (a.af != 0 && !a.proof) return tc_end(s, a.tick, TC_STALE);
        s->start = a.tick;
        s->mode = a.mode;
        /* The UI can receive TAP after the AF box is already moving.
         * An early LOCK is accepted only with the same observed SEARCH. */
        s->proof = a.proof;
        if (a.direct) { s->phase = TC_READY; return TC_TAP; }
        if (a.proof && a.af == 1u) { s->phase = TC_SEARCH; return TC_SEEK; }
        if (a.proof && a.af == 2u) { s->phase = TC_READY; return TC_MATCH; }
        s->phase = TC_WAIT;
        return TC_TAP;
    }
    if (!s->phase) return TC_NONE;
    if (a.tick - s->start >= TC_DEADLINE) return tc_end(s, a.tick, TC_TIMEOUT);
    if (!a.safe || a.mode != s->mode || (ev != 0x8044u && ev != 0x8046u))
        return tc_end(s, a.tick, TC_CANCEL);
    if (s->phase == TC_WAIT) {
        if (a.tick - s->start >= TC_BEGIN) return tc_end(s, a.tick, TC_TIMEOUT);
        /* An idle move is also possible in AREA mode. A separate search
         * observed later cannot prove that the move initiated autofocus. */
        if (a.af == 0) return a.proof ? tc_end(s, a.tick, TC_STALE) : TC_NONE;
        if (a.af != 1) return tc_end(s, a.tick, TC_STALE);
        s->proof = a.proof;
        s->phase = TC_SEARCH;
        return TC_SEEK;
    }
    if (s->phase != TC_SEARCH) return tc_end(s, a.tick, TC_CANCEL);
    if (a.proof != s->proof) {
        /* A nonzero proof may be latched once while still searching.
         * It must then remain identical through LOCK and final delivery. */
        if (s->proof || a.af != 1u) return tc_end(s, a.tick, TC_CANCEL);
        s->proof = a.proof;
    }
    if (a.af == 1) return TC_NONE;
    if (a.af != 2) return tc_end(s, a.tick, TC_CANCEL);
    if (!s->proof) return tc_end(s, a.tick, TC_UNPROVEN);
    s->phase = TC_READY;
    return TC_MATCH;
}

/* Recheck before delivery. Release only our own S2 even if disabled meanwhile. */
static inline unsigned tc_key(TcState *s, TcSample a) {
    if (s->phase == TC_RELEASE) {
        tc_end(s, a.tick, TC_SENT);
        return SG_S2 | SG_REL;
    }
    if (s->phase != TC_READY) return 0;
    if (!a.safe || a.mode != s->mode || a.tick - s->start >= TC_DEADLINE ||
        !s->proof || s->proof != a.proof || (!a.direct && a.af != 2)) {
        tc_end(s, a.tick, TC_CANCEL);
        return 0;
    }
    s->phase = TC_RELEASE;
    return SG_S2;
}
#endif
