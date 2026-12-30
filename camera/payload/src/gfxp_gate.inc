/* SPDX-License-Identifier: GPL-2.0-only
 * One-shot CCM/tone claims. Confirmed LUTs require a closed stage 8.
 * A and unavailable B grids use projection. A fresh gate for
 * this exact settings block is required in both cases.
 */
extern unsigned gfxp_preview_level(void);
typedef struct {
    const void *ctx;
    uint32_t choice;
} GfxpGate;
static GfxpGate gfxp_gate[2];
void gfxp_trial_end(void) {
    /* Invalidate the prepared grid and the gate. Never relabel an already
     * routed but as yet unclaimed ID4 as belonging to a later cursor. */
    GP_WR(gp_b.id,0u);
    gp_disarm();
    __atomic_store_n(&gfxp_gate[1].choice, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&gfxp_gate[1].ctx, 0, __ATOMIC_RELEASE);
}

static uint32_t gfxp_choice(uint32_t live) {
    uint32_t tag = live_read_fsim_pro_mode(live);
    if (live == 1u && tag - 1u < 3u)
        return tag | ((gfxp_preview_status() & 257u) << 16) | (gfxp_preview_level() << 4);
    return (live_read_custom_lut_mode() << 8u) | tag;
}

void gfxp_block_clear(const void *cfg) {
    for (unsigned i=0; i<2u; ++i)
        if (!cfg || __atomic_load_n(&gfxp_gate[i].ctx, __ATOMIC_ACQUIRE) == cfg) {
            __atomic_store_n(&gfxp_gate[i].choice, 0u, __ATOMIC_RELEASE);
            __atomic_store_n(&gfxp_gate[i].ctx, 0, __ATOMIC_RELEASE);
        }
}

static void gfxp_block_begin(const void *cfg, uint32_t live) {
    /* A still eligibility query on a different settings block does
     * not consume an unselected live gate. Once ID4 has been selected,
     * GET carries no output bit: disown that one hand-off on interleave.
     * Do not invalidate the immutable UI copy for the rest of the trial. */
    if (live == 1u) GP_WR(gp_b.armed,0u);
    else if (live || !cfg || cfg == GP_RD(gp_b.ctx) || GP_RD(gp_b.pending))
        gp_disarm();
    if (live > 1u) {
        gfxp_block_clear(0);
        return;
    }
    __atomic_store_n(&gfxp_gate[live].choice, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&gfxp_gate[live].ctx, cfg, __ATOMIC_RELEASE);
}

static void gfxp_no_stage8(const uint8_t *cfg, uint32_t live, uint32_t mode) {
    if (!cfg || cfg[0x142u] || !mode || mode > PRO_FSIM_USER_CUBE_MODE ||
        live_read_open_log_mode() || (mode == PRO_FSIM_USER_CUBE_MODE && !live_prepare_lut(mode, cfg))) return;
    uint32_t selected = gfxp_choice(live);
    if (!selected || photo_lut_mode(cfg, live) != mode ||
        __atomic_load_n(&gfxp_gate[live].ctx, __ATOMIC_ACQUIRE) != cfg) return;
    /* Two one-shot claims: CCM and tone. A reused settings address is
     * not evidence of the current frame's output decision. */
    __atomic_store_n(&gfxp_gate[live].choice, (selected << 2) | 3u, __ATOMIC_RELEASE);
}

uint32_t gfxp_block_mode(const uint8_t *cfg, uint32_t stage_bit) {
    if (!cfg || cfg[0x142u]) return 0u;
    uint32_t selected = 0u;
    uint32_t mode = 0u;
    for (unsigned live=0; live<2u; ++live) {
        GfxpGate *p = &gfxp_gate[live];
        if (__atomic_load_n(&p->ctx, __ATOMIC_ACQUIRE) != cfg) continue;
        selected = __atomic_load_n(&p->choice, __ATOMIC_ACQUIRE);
        if (!(selected & stage_bit) || gfxp_choice(live) != (selected >> 2) || live_read_open_log_mode()) {
            gfxp_block_clear(cfg);
            return 0u;
        }
        uint32_t current = photo_lut_mode(cfg, live);
        if (!current || (mode && current != mode)) return 0u;
        mode = current;
        if (!__atomic_compare_exchange_n(&p->choice, &selected, selected & ~stage_bit,
                                         0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE) ||
            __atomic_load_n(&p->ctx, __ATOMIC_ACQUIRE) != cfg) return 0u;
    }
    return mode;
}

const uint16_t *gfxp_block_cube(void) {
    return gp_read_cube(NULL);
}
