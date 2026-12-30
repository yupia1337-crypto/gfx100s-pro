"""GFX PRO 0.25.00. Sparse display scan and named-film preview/publication."""
from pathlib import Path

FEATURES = ()
TARGETS = tuple("payload/src/" + name for name in (
    "pro_live_assist.c", "gfxp_film_menu.inc", "gfxp_lut.inc",
    "pro_card_load.c", "pro_hw_lut_rawconv.c", "color_grid.h"))


def apply(src: Path):
    live, film, lut, card, raw, grid = (src / name for name in TARGETS)
    if grid.exists():
        raise ValueError("color_grid.h already present")
    data = {p: p.read_text("utf8") for p in (live, film, lut, card, raw)}

    def edit(path, before, after):
        if data[path].count(before) != 1:
            raise ValueError(f"Unexpected {path.name} near {before[:50]!r}")
        data[path] = data[path].replace(before, after)

    # Never sample fewer pixels or skip checking the clock. The full grid
    # remains available for patch neighbours, including dark boundary rows.
    edit(live, "glow_peaks(const u8 *luma, GlowPeak out[3])",
         "glow_peaks(const u8 *luma, const u8 span[64][2], GlowPeak out[3])")
    edit(live, """        for (unsigned x = 0; x < 96; ++x) {
            unsigned at = y*96 + x, peak = luma[at];""",
         """        for (unsigned x = span[y][0]; x < span[y][1]; ++x) {
            unsigned at = y*96 + x, peak = luma[at];""")
    edit(live, "    static GlowPeak peaks[3];", """    static GlowPeak peaks[3];
    /* Same sole drawing owner as peaks. Coordinates are local to one
     * sampling pass, never reused across changes of video geometry. */
    static uint16_t column[96];
    static u8 span[64][2];""")
    edit(live, """            R.t0=RD32(PRO_TMR_CUR);
            for (unsigned y=0;y<64;y++) {""",
         """            R.t0=RD32(PRO_TMR_CUR);
            for (unsigned x=0;x<96;x++) column[x]=(((2*x+1)*V.w)/384)*4;
            for (unsigned y=0;y<64;y++) {""")
    edit(live, """                for (unsigned x=0;x<96;x++) {
                    u32 v=RD32(row+(((2*x+1)*V.w)/384)*4);
                    u8 l=v, r=v>>8;
                    map[96*y+x]=l>r?l:r;
                }""",
         """                unsigned left=96, right=0;
                for (unsigned x=0;x<96;x++) {
                    u32 v=RD32(row+column[x]);
                    u8 l=v, r=v>>8, hi=l>r?l:r;
                    map[96*y+x]=hi;
                    if (hi>=208u) {
                        if (left==96u) left=x;
                        right=x+1u;
                    }
                }
                span[y][0]=left; span[y][1]=right;""")
    edit(live, "count=glow_peaks(map,peaks);", "count=glow_peaks(map,span,peaks);")

    # Skip the nested CUSTOM lookup on the committed path. A real cursor
    # must still pass gp_active_trial's fresh list, movie and dial checks.
    edit(film, """    uint32_t mode = gfx_pro_native_menus_get_film_sim_pro();
    if (monitor == 1u && gfxp_preview_mode() && custom != 3u && mode <= 4u &&""",
         """    unsigned cursor = monitor == 1u ?
        __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE) : 0u;
    unsigned possible = cursor && !(cursor & (GP_PENDING | GP_REVOKED)) && custom != 3u;
    if (custom && !possible) return 0u;
    uint32_t mode = gfx_pro_native_menus_get_film_sim_pro();
    if (possible && mode <= 4u && gfxp_preview_mode() &&""")

    # The colour transform still reads the unmodified master, never a
    # previous preview. Keep independent buffers and the existing flush.
    edit(lut, """    } else {
        for (uint32_t n = 0; n < LUT_WORDS; ++n) next_lut[n] = s_sd_stage[n];
    }""",
         """    } else if (!delta) {
#if defined(__clang__)
        /* All production slots are 64-byte aligned. Retain the scalar
         * path for a caller passing only a halfword-aligned destination. */
        if (!((uintptr_t)next_lut & 7u)) {
            for (uint32_t n=0; n<LUT_WORDS; n+=8u)
                __builtin_memcpy_inline(__builtin_assume_aligned(next_lut+n,8),
                                        s_sd_stage+n,16);
        } else
#endif
        for (uint32_t n = 0; n < LUT_WORDS; ++n) next_lut[n] = s_sd_stage[n];
    }""")
    edit(lut, """    if (delta) {
        for (uint32_t n = 0; n < PRO_HWLUT_NODE_COUNT; ++n) {""",
         """    if (delta) {
        const uint16_t *master = ram ? next_lut : s_sd_stage;
        for (uint32_t n = 0; n < PRO_HWLUT_NODE_COUNT; ++n) {
            next_lut[n*4u+3u] = master[n*4u+3u];""")
    edit(lut, "int32_t src = next_lut[n*4u+k];", "int32_t src = master[n*4u+k];")

    # Reject a grid which retained only its white endpoint. Only the
    # three dedicated film files have this invariant, not arbitrary CUBs.
    edit(card, '#include "gfxp_lut.inc"', '#include "gfxp_lut.inc"\n#include "color_grid.h"')
    edit(card, "    return s_job.kind != PRO_CARD_LUT ? read_text(s_job.kind, (uint32_t)rc) : read_cube(drive, (uint32_t)rc);",
         """    if (s_job.kind != PRO_CARD_LUT) return read_text(s_job.kind, (uint32_t)rc);
    rc = read_cube(drive, (uint32_t)rc);
    if (!rc && a->path[0] && a->value-10u < 3u && !color_grid_lit(s_sd_stage))
        return PRO_CUBE_ERR_SYNTAX;
    return rc;""")
    edit(raw, """static __attribute__((noinline)) unsigned gp_trial_lit(unsigned slot) {
    const uint16_t *white = &g_fsim_pro_lut_buf[slot][4u*(PRO_HWLUT_NODE_COUNT-1u)];
    return white[0] | white[1] | white[2];
}""", """#include "color_grid.h"
static __attribute__((noinline)) unsigned gp_trial_lit(unsigned slot) {
    return color_grid_lit(g_fsim_pro_lut_buf[slot]);
}""")
    data[grid] = Path(__file__).with_name(grid.name).read_text("utf8")
    for path, body in data.items():
        path.write_text(body, encoding="utf8", newline="\n")
