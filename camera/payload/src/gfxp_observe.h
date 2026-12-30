/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFXP_OBSERVE_H
#define GFXP_OBSERVE_H
#include "gfxp_blackbox.h"

#if defined(__arm__)
void gfxp_bb_note(uint32_t kind, uint32_t a, uint32_t b);
void gfxp_bb_ref(uint32_t seq, uint32_t tick);
void gfxp_bb_ui(uint32_t event);
void gfxp_bb_exit(uint32_t stage);
void gfxp_bb_menu(uint32_t group, uint32_t value, uint32_t stage);
void gfxp_bb_looks(void);
uint32_t gfxp_bb_request(uint32_t group, uint32_t value, const char *path);
void gfxp_bb_result(void);
void gfxp_bb_replacing(void);
void gfxp_bb_restored(uint32_t previous);
#else
/* The upstream host fixtures have no card task or UI. */
#define gfxp_bb_note(k,a,b) ((void)0)
#define gfxp_bb_ref(s,t) ((void)0)
#define gfxp_bb_ui(e) ((void)0)
#define gfxp_bb_exit(s) ((void)0)
#define gfxp_bb_menu(g,v,s) ((void)0)
#define gfxp_bb_looks() ((void)0)
#define gfxp_bb_request(g,v,p) pro_card_use(PRO_CARD_LUT,g,v,p)
#define gfxp_bb_result() ((void)0)
#define gfxp_bb_replacing() ((void)0)
#define gfxp_bb_restored(n) ((void)0)
#endif
#endif
