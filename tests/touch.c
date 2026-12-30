/* SPDX-License-Identifier: GPL-2.0-only
 * Host-only tests of the real state machine. No camera memory or event delivery.
 * The input 'safe' comes from tc_guard in the camera integration. This does
 * not establish why a particular contact was rejected by that earlier check.
 */
#ifdef NDEBUG
#error Assertions must be enabled
#endif
#include <assert.h>
#include <stdio.h>
#include "../camera/payload/src/gfxp_touch.h"

int main(void) {
    const unsigned tap = PRO_EV_TP_GESTURE_TAP;
    TcState s = {0};
    TcSample sample = {.tick = 100, .mode = 3, .proof = 41, .direct = 1};

    /* Rejected at TAP. Even a later good sample must not fire. */
    assert(tc_receive(&s, sample, tap, 41) == TC_BLOCKED);
    sample.safe = 1;
    sample.tick += TC_QUIET + 1;
    assert(tc_key(&s, sample) == 0);
    assert(tc_receive(&s, sample, tap, 41) == TC_REPEAT);
    sample.tick += TC_QUIET + 1;

    /* A change in contact proof cancels a ready shot. */
    sample.proof = 42;
    assert(tc_receive(&s, sample, tap, 42) == TC_TAP);
    sample.proof = 43;
    assert(tc_key(&s, sample) == 0);
    assert(s.phase == TC_IDLE);
    sample.tick += TC_QUIET + 1;

    /* A valid DIRECT tap emits exactly one press/release pair. */
    assert(tc_receive(&s, sample, tap, 43) == TC_TAP);
    assert(tc_key(&s, sample) == SG_S2);
    sample.safe = 0;
    assert(tc_key(&s, sample) == (SG_S2 | SG_REL));
    assert(tc_key(&s, sample) == 0);

    /* SHOT must wait for an AF search and a matching lock. */
    s = (TcState){0};
    sample = (TcSample){.tick = 500, .mode = 2, .safe = 1};
    assert(tc_receive(&s, sample, tap, 50) == TC_TAP);
    assert(tc_key(&s, sample) == 0);
    sample.tick++;
    sample.af = 1;
    sample.proof = 50;
    assert(tc_receive(&s, sample, 0x8044, 50) == TC_SEEK);
    assert(tc_key(&s, sample) == 0);
    sample.tick++;
    sample.af = 2;
    assert(tc_receive(&s, sample, 0x8046, 50) == TC_MATCH);
    assert(tc_key(&s, sample) == SG_S2);
    assert(tc_key(&s, sample) == (SG_S2 | SG_REL));
    puts("PASS touch state machine");
    return 0;
}
