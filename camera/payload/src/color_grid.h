/* SPDX-License-Identifier: GPL-2.0-only
 * Only RA, FC and W+. A nonzero top corner alone does not prove a lit
 * image. Check mid-grey too, before any strength mix can mask an empty
 * stage, and again at each existing live hand-off. RGB0, red fastest. */
#ifndef GFXP_COLOR_GRID_H
#define GFXP_COLOR_GRID_H
#include <stdint.h>
static inline unsigned color_grid_lit(const uint16_t *table) {
    _Static_assert(PRO_HWLUT_NODE_COUNT == 16u*16u*16u, "16 cube required");
    const uint16_t *mid = table + 4u*(8u*273u);
    const uint16_t *white = table + 4u*(PRO_HWLUT_NODE_COUNT-1u);
    return (mid[0] | mid[1] | mid[2]) && (white[0] | white[1] | white[2]);
}
#endif
