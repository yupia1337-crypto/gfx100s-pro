/* SPDX-License-Identifier: GPL-2.0-only
 * Observations belong to the application instance, never to the SD reader.
 * The panel only reads these words. A route sampled during a change cannot
 * validate a later selection, even when the same numeric slot is reloaded.
 */
#ifndef GFXP_LUT_LOOK_H
#define GFXP_LUT_LOOK_H
#include <stdint.h>

#if defined(__arm__)
extern uint32_t gfxp_look_epoch, gfxp_look_route[2];
extern uint32_t gfxp_diag_look(unsigned key);
extern uint32_t gfxp_strength_get(void);
extern uint32_t gfxp_dehaze_get(void);
extern uint32_t gfxp_strength_request(void);
extern uint32_t gfxp_level_position(void);
extern void gfxp_lut_early(void);
extern uint32_t gfxp_strength_ready(void);
extern uint32_t gfxp_strength_store(uint32_t v);
extern uint32_t gfxp_lut_keep(uint32_t request, uint32_t group, uint32_t value);

static inline uint32_t gfxp_look_serial(void) {
    return __atomic_load_n(&gfxp_look_epoch, __ATOMIC_ACQUIRE);
}

/* Only the menu task changes selections. */
static inline void gfxp_look_changed(void) {
    __atomic_store_n(&gfxp_look_epoch, gfxp_look_serial() + 256u, __ATOMIC_RELEASE);
}
static inline void gfxp_look_sample(uint32_t serial, unsigned live, uint32_t mode) {
    if (live <= 1u && mode <= 6u && serial == gfxp_look_serial())
        __atomic_store_n(gfxp_look_route + live, serial | (mode + 1u), __ATOMIC_RELEASE);
}
#else
#define gfxp_look_changed() ((void)0)
#define gfxp_look_serial() 0u
#define gfxp_strength_get() 2u
#define gfxp_dehaze_get() 5u
#define gfxp_strength_ready() 0u
#define gfxp_look_sample(s,l,m) ((void)(s))
#endif
#endif

