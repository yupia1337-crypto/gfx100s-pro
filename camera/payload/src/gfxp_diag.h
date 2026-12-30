/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFXP_DIRECT_DIAG_H
#define GFXP_DIRECT_DIAG_H
enum {
    DX_CORE, DX_WORKER, DX_DRIVE, DX_LUT, DX_IMAGE, DX_SAVE, DX_FIRST,
    DX_BB, DX_GP, DX_HDF, DX_TOUCH, DX_VIDEO, DX_ACCEPTED, DX_IO, DX_COUNT
};
#if defined(__arm__)
extern unsigned gfxp_diag_words[DX_COUNT];
/* State is stored plus one, so an untouched slot is distinguishable from
 * an observed zero. No clocks, peripherals, waits or notification calls. */
static inline void dx_state(unsigned key, unsigned n) {
    __atomic_store_n(gfxp_diag_words+key,n+1u,__ATOMIC_RELAXED);
}
static inline void dx_first(unsigned key, unsigned n) {
    unsigned old=0;
    /* One retry on a lost exclusive reservation; never replace a winner. */
    for (unsigned i=0;i<2u && !old;++i)
        if (__atomic_compare_exchange_n(gfxp_diag_words+key,&old,n+1u,1,
                                        __ATOMIC_RELAXED,__ATOMIC_RELAXED)) break;
}
static inline void dx_hit(unsigned key) {
    unsigned *slot=gfxp_diag_words+key;
    unsigned n=__atomic_load_n(slot,__ATOMIC_RELAXED);
    for (unsigned i=0;i<2u && n<99u;++i)
        if (__atomic_compare_exchange_n(slot,&n,n+1u,1,
                                        __ATOMIC_RELAXED,__ATOMIC_RELAXED)) break;
}
#else
static inline void dx_state(unsigned k,unsigned n) { (void)k; (void)n; }
static inline void dx_first(unsigned k,unsigned n) { (void)k; (void)n; }
static inline void dx_hit(unsigned k) { (void)k; }
#endif
static inline unsigned dx_busy(unsigned n) { dx_state(DX_IO,n); return 0u; }
#endif
