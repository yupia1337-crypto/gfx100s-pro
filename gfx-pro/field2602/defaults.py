"""0.26.02. Establish one set of cold defaults, then let the menu own the state."""
from resident import layout, VERSION

def apply(root):
    src=root/'payload/src'
    change=layout.change
    # Initialised RAM, not a lazy "zero means default" read: OFF is a valid
    # explicit setting for each of these controls throughout the current boot.
    change(src/'gfxp_native.inc',[
        ('static uint8_t s_gfxp_values[GP_N];',
         '''/* Personal cold start. 2 = AMBER LED, 3 = RED HALO HIGH. */
static uint8_t s_gfxp_values[GP_N] = {
    [GP_PANEL] = 1u, [GP_DATE] = 2u, [GP_HALO] = 3u
};''')])
    change(src/'gfxp_blackbox.h',[
        ('#define GFXP_BB_VERSION "0.26.01"',f'#define GFXP_BB_VERSION "{VERSION}"')])
    # pro_touch_context defines bit 7 clear as lifted. Phase 1 witnesses
    # DOWN. Requiring a lift there discarded a finger still on the glass.
    # Keep the original lift, contact-id and idle checks at TAP and release.
    change(src/'gfxp_touch.inc',[
        ('if ((UI8(UI_TP + 0x2Cu) & 0x80u) || UI8(UI_TP + 0x3Eu)) return TD_TOUCH;',
         '''/* A lift is required only after DOWN. Always reject a second finger. */
    if ((!down && (UI8(UI_TP + 0x2Cu) & 0x80u)) || UI8(UI_TP + 0x3Eu)) return TD_TOUCH;''')])
    # GFXBOX has a continuous numbering space across minor releases. Require a
    # single version and origin throughout the last block, including the seal.
    change(src/'gfxp_blackbox_writer.inc',[
        ('    uint32_t last_ref=0u,last_beat=0u,beat_seen=0u;',
         '''    uint32_t last_ref=0u,last_beat=0u,beat_seen=0u;
    const char *prefix=BB_PREFIX;
    const char *probe=p;
    if (bb_text(&probe,end,"0.26.01," BB_ORIGIN ",")) prefix="0.26.01," BB_ORIGIN ",";'''),
        ('if (!bb_text(&p,end,BB_PREFIX)) return unknown;',
         'if (!bb_text(&p,end,prefix)) return unknown;'),
        ('wall_resume_code = pref ? pref : legacy==3u ? 2u : 0u;',
         '''/* Keep the saved library slot and motion. Every boot starts
             * positive even after OFF/INVERT. A current UI commit still wins
             * through gfxp_wall_restore's compare/exchange. */
            wall_resume_code = pref ? 2u + 3u*((pref-1u)/3u) : legacy==3u ? 2u : 0u;''')])
