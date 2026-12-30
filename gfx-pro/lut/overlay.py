"""Apply only to an isolated copy of the public six-slot sources.
SPDX-License-Identifier: GPL-2.0-only
"""
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "camera-lut/upstream"
FEATURES = ("hwlut", "card_files")
FILMS = ("Portra400", "KodakGold200", "Cinestill800T", "Vision3_500T", "FujiSuperia")


def once(text, anchor, new):
    if text.count(anchor) != 1:
        raise ValueError(f"unexpected six-slot source near {anchor[:55]}")
    return text.replace(anchor, new)


def ram_tables(root, luts):
    # Use the same upstream XP4 resampler as the build-time --cube option.
    # Keep the card's six full-precision files independent of these five defaults.
    spec = spec_from_file_location("gfxp_lut_reference", root/"packer/user_looks.py")
    model = module_from_spec(spec)
    spec.loader.exec_module(model)
    lines = ["/* Generated defaults, RGB8. See gfx-pro/lut/HANDOFF.md for attribution. */"]
    for i, name in enumerate(FILMS):
        nodes = model.load_cube(luts/(name+".cube"))
        if len(nodes)!=16384 or any(nodes[3::4]):
            raise ValueError(f"invalid default {name}")
        rgb = [(v*255+2047)//4095 for j,v in enumerate(nodes) if j%4!=3]
        # Leave headroom in both linker regions, checked by the upstream linker.
        section = ' __attribute__((section(".rodata.pro_room.look")))' if i==4 else ''
        # Red is the fastest axis. Predict +17 for red and 0 for G/B.
        # Four-bit signed residuals with an absolute byte for every escape.
        codes, extra = [], []
        for j, v in enumerate(rgb):
            pred = (rgb[j-3] if j>=3 else 0) + (17 if j%3==0 else 0)
            residual = v-pred
            if -7 <= residual <= 7:
                codes.append(7+residual)
            else:
                codes.append(15)
                extra.append(v)
        stream = [a|(b<<4) for a,b in zip(codes[::2],codes[1::2])]+extra
        lines.append(f"static const uint8_t ram_rgb{i}[{len(stream)}]{section} = {{")
        lines.extend(','.join(map(str,stream[j:j+48]))+',' for j in range(0,len(stream),48))
        lines.append("};")
    lines.append("static const uint8_t *const ram_looks[] = {ram_rgb0,ram_rgb1,ram_rgb2,ram_rgb3,ram_rgb4};")
    return '\n'.join(lines)+'\n'


def cube_stream(hw):
    start=hw.index('static int parse_cube_q16(')
    stop=hw.index('static int parse_u32_tok(',start)
    hw=once(hw,hw[start:stop],(HERE/'gfxp_decimal.inc').read_text('utf8')+'\n')
    hw=once(hw,"if (!parse_u32_tok(&p, &dim))",
            "if (!parse_u32_tok(&p, &dim) || !gfxp_end_of_value(p))")
    hw=once(hw,"        char c = chunk[i];",r"""        char c = chunk[i];
        if (c == '\0') {
            st->error_code = (uint8_t)(-PRO_CUBE_ERR_SYNTAX);
            return PRO_CUBE_ERR_SYNTAX;
        }""")
    # reserved[0] belongs to the zeroed ProCubeStream, no ABI change.
    for key,mask in (("DOMAIN_MIN",1),("DOMAIN_MAX",2),("LUT_3D_INPUT_RANGE",3)):
        anchor='    if (starts_with_kw(p, "'+key+'")) {'
        hw=once(hw,anchor,anchor+f"""
        if (st->parsed_nodes || (st->reserved[0] & {mask}u)) return PRO_CUBE_ERR_SYNTAX;
        st->reserved[0] |= {mask}u;""")
    for end in ("st->dom_min_q16[0] = v[0];","st->dom_max_q16[0] = mx[0];"):
        hw=once(hw,end,"if (!gfxp_end_of_value(p)) return PRO_CUBE_ERR_SYNTAX;\n        "+end)
    return hw


def apply(root, luts=None):
    root = Path(root).resolve()
    if root==BASE.resolve() or (root/"payload/src/pro_card_load.c").resolve().is_relative_to(BASE.resolve()):
        raise ValueError("work on a fresh source copy only")
    src = (root/"payload/src").resolve(strict=True)
    if not src.is_relative_to(root) or src.is_relative_to(BASE.resolve()):
        raise ValueError("redirected payload source")
    for name in ("pro_card_load.c","pro_card_load.h","pro_menu_cancel.inc","pro_native_menus.c","pro_hw_lut_rawconv.c","pro_display_touch_60hz.c",
                 "gfxp_ram_tables.inc","gfxp_lut.inc"):
        path = src/name
        if path.is_symlink() or (path.exists() and (path.stat().st_nlink != 1 or name.startswith("gfxp"))):
            raise ValueError("linked or existing overlay file " + name)
    hw = cube_stream((src/"pro_hw_lut_rawconv.c").read_text("utf8"))
    card = (src/"pro_card_load.c").read_text("utf8")
    menu = (src/"pro_native_menus.c").read_text("utf8")
    cancel = (src/"pro_menu_cancel.inc").read_text("utf8")
    hdr = (src/"pro_card_load.h").read_text("utf8")
    events = (src/"pro_display_touch_60hz.c").read_text("utf8")
    # Reuse the existing UI receive path. Do not add a new hook, manufacture
    # an event, or have task 146 call a UI function.
    anchor = "    const uint32_t ev_id = *ev_id_ptr;"
    events = once(events, anchor, """    extern void gfxp_lut_ui_received(void);
    gfxp_lut_ui_received();
""" + anchor)
    anchor = "    pro_card_apply(!CANCEL_OPEN);"
    cancel = once(cancel, anchor, anchor + """
}

void gfxp_lut_ui_received(void) {
    if (CANCEL_OPEN || !pro_card_due()) return;
    uint32_t requests[PRO_CARD_KINDS];
    pro_card_asked(requests);
    if (requests[PRO_CARD_LUT]) card_check();""")
    card = once(card, "static uint32_t ms(void)", '#include "gfxp_lut.inc"\n\nstatic uint32_t ms(void)')
    cancel = once(cancel, "    pro_card_asked(s_asked);", "    gfxp_preserve_lut();\n    pro_card_asked(s_asked);")
    hdr = once(hdr, "void pro_card_asked(", "void gfxp_preserve_lut(void);\nvoid pro_card_asked(")
    card = once(card, "        if (q->want == number[k]) continue;", """        if (q->want == number[k]) continue;
        if (k == PRO_CARD_LUT && number[k] && number[k] == s_saved_lut.want && q->last != number[k]) {
            if (where() != s_saved_lut.position) {
                q->want = 0u;
                s_reason[k] = PRO_CARD_BUSY;
                continue;
            }
            pro_card_use(k, s_saved_lut.group, s_saved_lut.value, pro_named_path(s_saved_lut.value));
            if (s_ram_request == number[k]) s_ram_request = q->want;
            continue;
        }""")
    card = once(card, "uint16_t *spare = spare_lut();", "uint16_t *spare = s_sd_stage;")
    card = once(card, "return rc ? rc : ((const Msg *)msg)->id == WAKE;", """if (rc || ((const Msg *)msg)->id != WAKE) return rc;
    /* Also drain the request that woke an already sleeping receive. */
    work();
    return 1u;""")
    card = once(card, "if (kind == PRO_CARD_LUT) gfx_pro_hwlut_set_card_lut(spare_lut());",
                "if (kind == PRO_CARD_LUT) publish_lut(value);")
    card = once(card, "uint32_t pro_card_due(void) { return s_due; }", """uint32_t pro_card_due(void) {
    const Ask *q = &s_ask[PRO_CARD_LUT];
    return s_due || (q->want && q->want != s_ram_request && k_ram_candidate(PRO_CARD_LUT, q));
}""")
    card = once(card, "if (!q->want || q->done != q->want) continue;", """if (!q->want) continue;
        if (q->done != q->want) {
            /* No file result yet. Only a confirmed factory slot has a RAM look.
             * Keep want alive: the SD file still wins when it is complete. */
            if (k_ram_candidate(k, q) && q->want != s_ram_request) {
                if (!allowed() || !UI_FREE()) { left = 1u; continue; }
                if (q->where != where()) {
                    q->want = 0u;
                    s_reason[k] = PRO_CARD_BUSY;
                    continue;
                }
                s_ram_request = q->want;
                s_use_ram = 1u;
                s_using = PRO_CARD_LUT + 1u;
                UI_COMMIT(q->group, q->value);
                s_using = 0u;
                s_use_ram = 0u;
            }
            continue;
        }""")
    anchor = "const uint32_t g_pro_card_reader = 0u;"
    card = once(card, anchor, anchor+'\nvoid gfxp_preserve_lut(void) {}\nuint32_t gfxp_ram_slot(void) { return 0u; }')
    hdr = once(hdr, "uint32_t pro_card_due(void);", "uint32_t gfxp_ram_slot(void);\nuint32_t pro_card_due(void);")

    # A final OK store can be followed by BACK on the parent before its
    # first GET. The latter must not cancel an already accepted selection.
    # Retain the opening and hover snapshots for a real BACK in the picker.
    anchor = "if (ui && s_store_depth == 1u) handled = card_waits(disp_grp, item_val, handled);"
    cancel = once(cancel, anchor, anchor + """
    if (ui && s_store_depth == 1u && !card_kept(PRO_MENU_CUSTOM_3D_LUT, item_val) && !pro_card_applying() &&
        disp_grp == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT &&
        (item_val <= 2u || pro_named_slot(item_val)) && CANCEL_EVENT == EV_OK)
        __atomic_store_n(&s_copy_valid, 0u, __ATOMIC_RELEASE);""")
    # Moving the cursor must not publish a table. Defer until leaving the
    # cancellable list. Re-entering it must not consume a pending status as OFF.
    anchor = "if (!__atomic_exchange_n(&s_copy_valid, 0u, __ATOMIC_ACQ_REL) || back != 1u || s_copy_fn != 1u || cancel_list() != s_copy_list) return;"
    cancel = once(cancel, anchor, """uint32_t had = __atomic_exchange_n(&s_copy_valid, 0u, __ATOMIC_ACQ_REL);
    if (!back) {
        /* An immediate exit may have no subsequent GET/GATE in Live View. */
        if (pro_card_due()) pro_card_apply(!CANCEL_OPEN);
        return;
    }
    if (!had || back != 1u || s_copy_fn != 1u || cancel_list() != s_copy_list) return;""")
    # A status read from the parent never substitutes for a selectable child
    # value. Keep the old numeric codes, shortcuts and card error rows intact.
    menu = once(menu, "if (on && CANCEL_OPEN && ((const FujiMenuTable *)(uintptr_t)CANCEL_LIST)->disp_grp == PRO_DGRP_BASE + idx) return 0u;",
                """uint32_t list = cancel_list();
    if ((on || (idx == PRO_MENU_CUSTOM_3D_LUT && !__atomic_load_n(&s_copy_valid, __ATOMIC_ACQUIRE))) && list &&
        ((const FujiMenuTable *)(uintptr_t)list)->disp_grp == PRO_DGRP_BASE + idx) return 0u;""")
    menu = once(menu, '    { "DISP.", "DISPLAY ONLY" },\n    { "BOTH",  "STILLS + DISPLAY" },',
                '    { "FILE LV", "FILE / DISPLAY ONLY" },\n    { "FILE ALL", "FILE / STILL + DISPLAY" },')
    anchor = "static const ProExtraChoice k_pro_extra[] __attribute__((used)) = {"
    menu = once(menu, anchor, anchor+'\n'+'\n'.join(
        '    { PRO_MENU_CUSTOM_3D_LUT, 0x%Xu, 0xFFu, 0u, "%s", "%s" },' % (0x89+i, tag, tag)
        for i,tag in enumerate(("RAM P", "RAM G", "RAM C", "RAM V", "RAM F", "JPG 3D-", "LV 3D-", "3D OFF"))))
    # Observe, never force the stock output gate. A route/pointer lookup alone
    # does not prove the display or JPEG pipe requested the 3D stage.
    anchor = "void gfx_pro_hwlut_set_card_lut(const uint16_t *lut) {"
    hw = once(hw, anchor, """static uint32_t gfxp_blocked_outputs;
uint32_t gfxp_lut_blocked(void) { return __atomic_load_n(&gfxp_blocked_outputs, __ATOMIC_ACQUIRE); }
""" + anchor + "\n    __atomic_store_n(&gfxp_blocked_outputs, 0u, __ATOMIC_RELEASE);\n   ")
    anchor = "uint32_t gfx_pro_hwlut_live_enabled(const void *ctx, uint32_t is_liveview) {"
    hw = once(hw, anchor, """static uint32_t gfxp_gate_check(const void *ctx, uint32_t is_liveview);
""" + anchor + """
    uint32_t enabled = gfxp_gate_check(ctx, is_liveview);
    if (is_liveview <= 1u && pro_named_slot(live_read_custom_lut_mode())) {
        uint32_t bit = 1u << is_liveview;
        if (enabled) __atomic_fetch_and(&gfxp_blocked_outputs, ~bit, __ATOMIC_RELEASE);
        else __atomic_fetch_or(&gfxp_blocked_outputs, bit, __ATOMIC_RELEASE);
    }
    return enabled;
}

static uint32_t gfxp_gate_check(const void *ctx, uint32_t is_liveview) {""")
    anchor = "static uint32_t card_news(uint32_t idx, uint32_t on) {"
    menu = once(menu, anchor, "extern uint32_t gfxp_lut_blocked(void) __attribute__((weak));\n"+anchor)
    anchor = "    return says == PRO_CARD_LOADING || (says && (!on || pro_card_recent(kind))) ? PRO_REFUSED + says : 0u;"
    menu = once(menu, anchor, """    if (idx == PRO_MENU_CUSTOM_3D_LUT && on) {
        if (!says && gfxp_lut_blocked && pro_named_slot(gfx_pro_native_menus_get_val(idx))) {
            uint32_t denied = gfxp_lut_blocked();
            if (denied) return 0x8Du + denied;
        }
        uint32_t active = gfxp_ram_slot();
        if (active && active == gfx_pro_native_menus_get_val(idx) &&
            (!says || (says == PRO_CARD_LOADING && active == gfxp_ram_request_slot()) || !pro_card_recent(kind)))
            return 0x89u + active - PRO_NAMED_FIRST;
    }
""" + anchor)
    hdr = once(hdr,"uint32_t gfxp_ram_slot(void);","uint32_t gfxp_ram_slot(void);\nuint32_t gfxp_ram_request_slot(void);")
    card = once(card, "uint32_t gfxp_ram_slot(void) { return 0u; }",
                "uint32_t gfxp_ram_slot(void) { return 0u; }\nuint32_t gfxp_ram_request_slot(void) { return 0u; }")
    # The first UI query after a late SD completion may be the row predicate.
    anchor = "static void cancel_check(void);"
    menu = once(menu, anchor, anchor+"\nstatic void card_check(void);")
    anchor = "cancel_check();                         /* first: which rows of the page are grey depends on what BACK brings back */"
    menu = once(menu, anchor, anchor+"\n    card_check();")
    if luts is None:
        luts = HERE.parent/"card/LUTS" if (HERE.parent/"card").exists() else HERE.parents[1]/"LUTS"
    tables = ram_tables(root, Path(luts))
    for name, text in (("gfxp_ram_tables.inc",tables), ("gfxp_lut.inc",(HERE/"gfxp_lut.inc").read_text("utf8")),
                       ("pro_hw_lut_rawconv.c",hw), ("pro_display_touch_60hz.c",events),
                       ("pro_card_load.h",hdr), ("pro_card_load.c",card), ("pro_native_menus.c",menu),
                       ("pro_menu_cancel.inc",cancel)):
        (src/name).write_text(text, encoding="utf8")

