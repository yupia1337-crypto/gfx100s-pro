/* SPDX-License-Identifier: GPL-2.0-only
 * Included by gfxp_observe.c. The sole reader is the read-only VALUE row.
 * Touch and HDF retain their own slot-local state and reset semantics. */
#include "gfxp_diag.h"
extern unsigned gfxp_hdf_status(void);
extern unsigned gfxp_touch_display(void);
extern unsigned gfxp_touch_mode(void);
__attribute__((used,noinline))
unsigned gfxp_diag_value(unsigned key) {
    if (key==DX_CORE) return 10u;
    if (key>=DX_COUNT) return 100u;
    if (key==DX_HDF || key==DX_TOUCH) {
        unsigned state=key==DX_HDF ? gfxp_hdf_status() : gfxp_touch_display();
        /* Until the first result, distinguish OFF from a selected
         * TEST (T25), SHOT (T26) or DIRECT (T27) with no gesture yet observed. */
        if (!state && key==DX_TOUCH) {
            unsigned mode=gfxp_touch_mode();
            if (mode-1u<3u) return 24u+mode;
        }
        return state && state<=(key==DX_HDF ? 7u : 24u) ? state : 100u;
    }
    unsigned raw=__atomic_load_n(gfxp_diag_words+key,__ATOMIC_RELAXED);
    if (key==DX_WORKER || key==DX_IMAGE || key==DX_SAVE || key==DX_ACCEPTED)
        return raw>99u ? 99u : raw;
    return raw && raw<=100u ? raw-1u : 100u;
}

static inline void dx_note(unsigned kind,unsigned a) {
    if (kind==GFXP_BB_FILTER && (a==4u || a==5u)) dx_hit(DX_IMAGE);
    if (kind==GFXP_BB_VIDEO && a>=1u && a<=4u) dx_state(DX_VIDEO,a);
    if (kind==GFXP_BB_SAVE && a>=3u && a<=5u) dx_first(DX_FIRST,a+4u);
    if (kind==GFXP_BB_STORAGE && a>=1u && a<=4u) dx_first(DX_FIRST,a+9u);
}
