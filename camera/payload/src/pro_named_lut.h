/* SPDX-License-Identifier: GPL-2.0-only
 * GFX100S custom six-look edition, 2026-12-26. Fixed names keep card I/O
 * outside the UI, and leave the stock menu's open/cancel protocol intact. */
#ifndef PRO_NAMED_LUT_H
#define PRO_NAMED_LUT_H
#include <stdint.h>

/* 0..2 are the existing OFF / display / both. 3 stays reserved for NATURAL. */
enum { PRO_NAMED_FIRST = 4u, PRO_YUPIA_FIRST = 13u, PRO_NAMED_LIMIT = 14u, PRO_NAMED_PATH = 24u };
#define PRO_NAMED_FILES(X) \
    X("POR", "PORTRA 400", "Portra400.cube")    \
    X("GOLD", "GOLD 200", "KodakGold200.cube") \
    X("CINE", "CINESTILL 800T", "Cinestill800T.cube")\
    X("V3", "VISION3 500T", "Vision3_500T.cube") \
    X("FUJI", "FUJI SUPERIA", "FujiSuperia.cube")  \
    X("MY", "MY STYLE", "MyStyle.cube") \
    X("RA", "REALA ACE", "RA.CUB") \
    X("FC", "FORTE CHROME", "FC.CUB") \
    X("W+", "WARM NEG+", "WPLUS.CUB")

#define CHECK_PATH(short_name, label, name) \
    _Static_assert(sizeof("LUTS\\" name) <= PRO_NAMED_PATH, "LUT path exceeds card request");
PRO_NAMED_FILES(CHECK_PATH)
#undef CHECK_PATH

static inline int pro_named_slot(uint32_t value) {
    return value >= PRO_NAMED_FIRST && value < PRO_NAMED_LIMIT;
}

/* Only external GP/BB readers retain the 39-look numbering.
 * In particular, 13 on the wire still means the former Y01. */
static inline uint32_t pro_named_wire(uint32_t v) {
    return v == PRO_YUPIA_FIRST ? 37u : v;
}
#define PRO_YUPIA_PATH "LUTS\\Y25.CUB"
_Static_assert(sizeof PRO_YUPIA_PATH <= PRO_NAMED_PATH, "Y25 request length");
static inline const char *pro_named_path(uint32_t value) {
#define PATH_ROW(short_name, label, name) "LUTS\\" name,
    static const char *const paths[] = { PRO_NAMED_FILES(PATH_ROW) PRO_YUPIA_PATH };
#undef PATH_ROW
    _Static_assert(sizeof paths / sizeof paths[0] == PRO_NAMED_LIMIT - PRO_NAMED_FIRST, "slot count");
    return pro_named_slot(value) ? paths[value - PRO_NAMED_FIRST] : (const char *)0;
}
#endif
