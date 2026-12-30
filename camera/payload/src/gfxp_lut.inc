#include "gfxp_observe.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * The worker can complete before, during or after a RAM publish. It only
 * writes the third table; only the UI alternates the actual output buffers.
 * The loader leaves the table untouched until a newer request supersedes it.
 */
#include "gfxp_ram_tables.inc"
#include "pro_native_menus.h"
#if defined(__arm__)
uint32_t gfxp_look_epoch, gfxp_look_route[2];
static uint32_t look_source;

/* Read-only. Source describes the latest publication, including after OFF.
 * A mode describes an observed return, never a measurement of the pixels. */
__attribute__((used,noinline)) uint32_t gfxp_diag_look(unsigned key) {
    if (key == 0u) {
        if (__atomic_load_n(&g_pro_menu_state.magic, __ATOMIC_ACQUIRE) != PRO_MENU_STATE_MAGIC) return 100u;
        uint32_t v = __atomic_load_n(&g_pro_menu_state.values[PRO_MENU_CUSTOM_3D_LUT], __ATOMIC_ACQUIRE);
        return v <= 2u || pro_named_slot(v) ? v : 100u;
    }
    if (key == 1u) return __atomic_load_n(&look_source, __ATOMIC_ACQUIRE);
    if (key > 3u) return 100u;
    uint32_t r = __atomic_load_n(&gfxp_look_route[3u-key], __ATOMIC_ACQUIRE);
    return (r & 255u) && (r & ~255u) == gfxp_look_serial() ? (r & 255u) - 1u : 100u;
}
#endif

static _Alignas(64) uint16_t s_sd_stage[LUT_WORDS];
static uint32_t s_ram_request, s_use_ram;
static uint8_t s_ram_slot;
static struct { uint32_t want, group, value, position; } s_saved_lut;

/* The single read slot can be reused by a hover in the next list. Remember
 * the old request, never its partially overwritten staging buffer. */
void gfxp_preserve_lut(void) {
    const Ask *q = &s_ask[PRO_CARD_LUT];
    s_saved_lut.want = q->path[0] && pro_named_slot(q->value) ? q->want : 0u;
    s_saved_lut.group = q->group;
    s_saved_lut.value = q->value;
    s_saved_lut.position = q->where;
}

static uint32_t k_ram_candidate(uint32_t kind, const Ask *q) {
    return kind == PRO_CARD_LUT && q->path[0] && q->value >= PRO_NAMED_FIRST &&
           q->value < PRO_NAMED_FIRST + sizeof ram_looks / sizeof ram_looks[0] &&
           /* Same-slot reload: keep the user's SD look until the replacement
            * is complete. A read error must leave the current output intact. */
           (s_ram_slot || !gfx_pro_hwlut_card_lut() ||
            gfx_pro_native_menus_get_val(PRO_MENU_CUSTOM_3D_LUT) != q->value);
}

uint32_t gfxp_ram_slot(void) { return s_ram_slot; }
uint32_t gfxp_ram_request_slot(void) {
    const Ask *q = &s_ask[PRO_CARD_LUT];
    uint32_t id = q->want;
    if (!id && s_reason[PRO_CARD_LUT] == PRO_CARD_NO_FILE) id = q->last;
    return id && id == s_ram_request ? q->value : 0u;
}

/* Column pairs: luma byte, chroma gain (unity 128). The packer copies
 * these immutable inputs into the existing menu arena for both slots. */
__attribute__((used,section(".pro_menu_tables"),aligned(4)))
const uint8_t g_gfxp_haze[11][34] = {
    {51,121,91,92,109,52,125,45,140,45,154,45,165,45,172,45,181,45,190,45,198,45,207,59,216,70,220,88,229,110,242,123,255,128},
    {30,123,70,101,89,71,105,58,122,58,137,58,150,53,160,45,171,45,181,45,191,58,201,69,212,78,218,95,228,113,242,124,255,128},
    {13,125,52,112,71,91,88,80,105,80,121,83,135,83,147,74,160,64,172,65,183,75,195,82,207,88,215,101,227,116,241,125,255,128},
    {0,127,37,121,56,109,73,101,89,98,106,99,121,103,135,100,150,91,163,88,175,93,189,97,202,99,213,108,226,119,240,126,255,128},
    {0,128,25,127,43,123,59,118,76,115,92,114,108,116,123,118,138,116,153,112,167,112,182,112,197,113,210,116,224,122,240,126,255,128},
    {0,128,16,128,32,128,48,128,64,128,80,128,96,128,112,128,128,128,143,128,159,128,175,128,191,128,207,128,223,128,239,128,255,128},
    {0,128,13,129,28,132,43,136,59,139,75,140,91,141,107,139,123,138,139,138,155,139,171,142,186,146,202,144,220,136,238,130,255,128},
    {0,128,10,129,25,134,39,142,54,149,69,153,85,156,102,155,118,151,134,149,150,152,166,160,179,169,197,166,217,148,236,133,255,128},
    {0,129,8,131,21,137,35,148,50,159,64,167,80,173,97,175,113,171,129,164,145,165,160,179,171,197,190,193,214,164,234,137,255,128},
    {0,129,4,133,18,140,31,152,44,167,58,180,74,193,91,200,107,197,123,186,139,184,154,201,162,211,182,211,210,182,232,142,255,129},
    {0,130,1,136,13,145,26,157,38,173,52,190,68,208,85,211,101,211,117,211,132,211,147,211,151,211,172,211,205,206,230,148,255,129},
};
static uint8_t s_dehaze = 5u;
/* 0..10 are the original manual choices. 11 selects a signed preset.
 * Only successful CUSTOM publication changes the selection. */
static int gp_auto_for(uint32_t value) {
    static const int8_t amount[] = {-9};
    _Static_assert(sizeof(amount)==PRO_NAMED_LIMIT-PRO_YUPIA_FIRST, "XMP slot count");
    uint32_t index = value - PRO_YUPIA_FIRST;
    return index < sizeof(amount) ? amount[index] : 0;
}
#if defined(__arm__)
int gfxp_xmp_dehaze(void) { return gp_auto_for(gfxp_diag_look(0u)); }
#endif

/* 12-bit RGB0, after the existing mix. Preserve both interpolation
 * fractions until the final rounding. All intermediates fit signed 32 bits. */
static PRO_ROOM_CODE void gp_haze(uint16_t *rgb, const uint8_t *row) {
    for (unsigned n = 0; n < PRO_HWLUT_NODE_COUNT; ++n, rgb += 4) {
        int y = (54*rgb[0] + 183*rgb[1] + 19*rgb[2] + 128) >> 8;
        const uint8_t *p = row + 2*(y >> 8);
        int f = y & 255;
        int l = 256*p[0] + f*(p[2]-p[0]);
        int s = 256*p[1] + f*(p[3]-p[1]);
        for (unsigned k = 0; k < 3u; ++k) {
            int a = (l << 11) + s*(rgb[k]-y) + 16384;
            rgb[k] = (uint16_t)(a < 0 ? 0 : a >= (4095 << 15) ? 4095 : a >> 15);
        }
    }
}

/* Compute the curve once per publication. The effective level is the
 * exact signed XMP amount; only the final byte knots are rounded. */
static __attribute__((noinline)) void gp_project_haze(uint16_t *dst, uint32_t value, uint32_t level) {
    int amount = level == 11u ? gp_auto_for(value) : (int)level*20 - 100;
    if (!amount || amount < -100 || amount > 100) return;
    unsigned u = (unsigned)(amount + 100);
    unsigned i = u / 20u, w = u % 20u;
    const uint8_t *row = g_gfxp_haze[i];
    uint8_t mixed[34];
    if (w) {
        const uint8_t *next = g_gfxp_haze[i+1u];
        for (unsigned j=0; j<34u; ++j)
            mixed[j]=(uint8_t)(((20u-w)*row[j]+w*next[j]+10u)/20u);
        row=mixed;
    }
    gp_haze(dst, row);
}

static int32_t s_strength_delta;   /* zero means 100%, steps are 25% */
static uint8_t s_saved_master;
static uint32_t s_cube_writing;

static void preserve_master(void) {
    if (!s_saved_master && !s_ram_slot && gfx_pro_hwlut_card_lut()) {
        uint16_t *backup = spare_lut();
        for (uint32_t n = 0; n < LUT_WORDS; ++n) backup[n] = s_sd_stage[n];
        s_saved_master = 1u;
    }
}

static __attribute__((noinline)) void gp_render_into(uint16_t *next_lut, uint32_t value,
                                        uint32_t ram, int32_t delta, uint32_t haze) {
    if (ram) {
        const uint8_t *pred = ram_looks[value - PRO_NAMED_FIRST];
        const uint8_t *rgb = pred + 16;
        const uint32_t slot = value - PRO_NAMED_FIRST;
        const uint32_t bits = (slot == 0u || slot == 2u) ? 2u : 4u;
        const uint32_t escape = (1u << bits) - 1u;
        const uint8_t *raw = rgb + (PRO_HWLUT_NODE_COUNT * 3u * bits / 8u);
        uint32_t prev[3] = {0,0,0};
        for (uint32_t n = 0; n < PRO_HWLUT_NODE_COUNT; ++n) {
            for (uint32_t k = 0; k < 3u; ++k) {
                uint32_t i = 3u*n+k;
                uint32_t bit = i * bits;
                uint32_t d = (rgb[bit>>3] >> (bit&7u)) & escape;
                uint32_t v = d == escape ? *raw++ : prev[k] + (k ? 0u : (uint32_t)pred[n & 15u]) + d - (escape >> 1);
                prev[k] = v;
                next_lut[4u*n+k] = (uint16_t)((4095u*v + 127u)/255u);
            }
            next_lut[4u*n+3] = 0u;
        }
    } else if (!delta) {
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
    }
    /* The working grid is always 16^3, R varying fastest. The three
     * components are 12-bit and the fourth word stays zero. No scaling of
     * a previously adjusted table, no changes to the 100% projection. */
    if (delta) {
        const uint16_t *master = ram ? next_lut : s_sd_stage;
        for (uint32_t n = 0; n < PRO_HWLUT_NODE_COUNT; ++n) {
            next_lut[n*4u+3u] = master[n*4u+3u];
            for (uint32_t k = 0; k < 3u; ++k) {
                int32_t id = (int32_t)(((n >> (k*4u)) & 15u) * 273u);
                int32_t src = master[n*4u+k];
                int32_t mix = src*4 + (src-id)*delta + 2;
                next_lut[n*4u+k] = (uint16_t)(mix <= 0 ? 0 : mix >= 16380 ? 4095 : mix >> 2);
            }
        }
    }
    if (haze != 5u) gp_project_haze(next_lut, value, haze);
    pro_hwlut_dcache_clean_range(next_lut, sizeof s_lut_a, 0);
}

#if defined(__arm__)
static uint32_t allowed(void);
static uint32_t where(void);
static uint32_t ms(void);
unsigned gfxp_trial_ticket(void) {
    return __atomic_load_n(&s_ask[PRO_CARD_LUT].want, __ATOMIC_ACQUIRE);
}
/* UI owns the request. A worker can write the staging area only until
 * done is released. Do not borrow that area's address, even temporarily. */
unsigned gfxp_trial_copy(unsigned tag, unsigned n, uint16_t *dst, unsigned mix) {
    const Ask *q = &s_ask[PRO_CARD_LUT];
    if (!n || s_using || q->value != 9u + tag || !q->path[0] ||
        q->group != PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT ||
        q->where != where() || ms() - q->asked > LOST_MS || !allowed()) return 2u;
    if (__atomic_load_n(&q->done, __ATOMIC_ACQUIRE) != n) return 0u;
    if (q->rc || !UI_FREE() || __atomic_load_n(&s_cube_writing, __ATOMIC_ACQUIRE)) return 2u;
    gp_render_into(dst, q->value, 0u, (int32_t)mix - 2, 5u);
    return n == gfxp_trial_ticket() && n == q->done ? 1u : 2u;
}
#endif

static void render_lut(uint32_t value, uint32_t ram, int32_t delta, uint32_t haze) {
    uint16_t *next_lut = spare_lut();
    gp_render_into(next_lut, value, ram, delta, haze);
    gfx_pro_hwlut_set_card_lut(next_lut);
    s_saved_master = 0u;
}

#if defined(__arm__)
/* USER.CUBE remains 35; old Y23 key 52 is accepted by the reader only. */
static uint32_t gp_lut_wire(uint32_t group, uint32_t value) {
    return group == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT ? pro_named_wire(value) : value;
}
#endif

static void publish_lut(uint32_t group, uint32_t value) {
    const uint32_t custom = group == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT;
    /* The separate film simulation USER entry keeps its original output. */
    /* Never carry a prior Y preset into GOLD, CineStill, or a film.
     * Only a pending RAM -> card upgrade keeps a live manual adjustment. */
    uint32_t level = 5u;
    if (custom) {
        if (value >= PRO_YUPIA_FIRST && value < PRO_NAMED_LIMIT) level = 11u;
        else if (!s_use_ram && s_ram_slot && s_ram_slot == value) level = s_dehaze;
    }
    render_lut(value, s_use_ram, custom ? s_strength_delta : 0, level);
    if (custom) __atomic_store_n(&s_dehaze, (uint8_t)level, __ATOMIC_RELEASE);
    s_ram_slot = (uint8_t)(s_use_ram ? value : 0u);
#if defined(__arm__)
    uint32_t source = custom ? value + (s_use_ram ? 50u : 0u) : 0u;
    __atomic_store_n(&look_source, source, __ATOMIC_RELEASE);
#endif
    gfxp_bb_note(GFXP_BB_LUT,s_use_ram ? 4u : 5u,gp_lut_wire(group,value));
}

#include "gfxp_capture_event.h"
uint32_t gfxp_capture_lut_source(uint32_t lut) {
    if (__atomic_load_n(&s_using, __ATOMIC_ACQUIRE)) return GFXP_CAPTURE_UNKNOWN;
    if (!lut) return GFXP_CAPTURE_LUT_OFF;
    if (gfx_pro_hwlut_has_user_cube()) return GFXP_CAPTURE_UNKNOWN;
    const uint16_t *table = gfx_pro_hwlut_card_lut();
    uint32_t ram = __atomic_load_n(&s_ram_slot, __ATOMIC_ACQUIRE);
    if (!table || (table != s_lut_a && table != s_lut_b) ||
        __atomic_load_n(&s_using, __ATOMIC_ACQUIRE) || table != gfx_pro_hwlut_card_lut())
        return GFXP_CAPTURE_UNKNOWN;
    if (!ram) return GFXP_CAPTURE_LUT_SD;
    return ram == lut && lut >= 4u && lut <= 8u ? GFXP_CAPTURE_LUT_RAM : GFXP_CAPTURE_UNKNOWN;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * UI-side result observation before pro_card_apply() consumes the request.
 * Never call pro_card_row just to observe a request: it can expire one. */
#if defined(__arm__)
static uint32_t bb_last_answer,bb_replacing;

/* drop_looks withdraws the outstanding request before the UI issues OK.
 * Count the same still-pending choice only once, even if its worker token
 * changes. A different group, slot, cancellation or a completed read ends it. */
void gfxp_bb_replacing(void) {
    const Ask *q=&s_ask[PRO_CARD_LUT];
    bb_replacing=q->want && q->want!=bb_last_answer ? (q->group<<8)|q->value : 0u;
}

void gfxp_bb_restored(uint32_t previous) {
    const Ask *q=&s_ask[PRO_CARD_LUT];
    if (q->want && q->want!=previous) gfxp_bb_note(GFXP_BB_LUT,1u,gp_lut_wire(q->group,q->value));
}

void gfxp_bb_result(void) {
    const Ask *q=&s_ask[PRO_CARD_LUT];
    uint32_t n=q->want;
    if (!n || n==bb_last_answer || __atomic_load_n(&q->done,__ATOMIC_ACQUIRE)!=n) return;
    int32_t rc=q->rc;
    uint32_t v=gp_lut_wire(q->group,q->value);
    if (n!=q->want || n!=q->done) return;
    bb_last_answer=n;
    gfxp_bb_note(GFXP_BB_LUT,rc ? 3u : 2u,v);
}

uint32_t gfxp_bb_request(uint32_t group,uint32_t value,const char *path) {
    uint32_t used=pro_card_use(PRO_CARD_LUT,group,value,path);
    if (!used && bb_replacing!=((group<<8)|value)) gfxp_bb_note(GFXP_BB_LUT,1u,gp_lut_wire(group,value));
    bb_replacing=0u;
    return used;
}
#endif
