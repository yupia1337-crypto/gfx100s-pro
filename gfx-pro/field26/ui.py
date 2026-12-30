"""GFX PRO 0.26.00. Extend the existing bilingual personal menus in place."""
from pathlib import Path

FEATURES = ()
EXTRA_SITES = ()
TARGETS = ("payload/src/pro_native_menus.c", "payload/src/pro_menu_cancel.inc",
           "payload/src/pro_ui_font_icons.c", "payload/src/pro_display_touch_60hz.c",
           "packer/gfxp_page.py", "payload/src/ui_local.inc")

EXTRA = {"T ON": "触控开", "T OFF": "触控关", "DEV": "预览", "ZH": "中文",
         "3D OFF": "三维关", "LV 3D-": "取景限", "JPG 3D-": "照片限",
         "P 50%": "预50%", "P 75%": "预75%", "P 100%": "预100%",
         "0.5 FPS": "0.5帧", "1 FPS": "1帧", "2 FPS": "2帧"}


def one(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unexpected UI parent: " + old[:56])
    return text.replace(old, new)


def apply(root: Path):
    paths = [root / name for name in TARGETS]
    if paths[-1].exists():
        raise ValueError("Already contains personal UI26")
    main, cancel, font, touch, page = [p.read_text("utf8") for p in paths[:-1]]
    extra = Path(__file__).with_name("ui_local.inc").read_text("utf8")
    main = one(main, "static uint8_t ui25_settings[2];  /* English, stock menu touch at startup */",
               "static uint8_t ui25_settings[2] = {2u, 1u};  /* follow language, allow stock touch */")
    main = one(main, "    if (!__atomic_load_n(ui25_settings, __ATOMIC_RELAXED)) return 0;\n", "")
    main = one(main, '#include "gfxp_native.inc"', '#include "gfxp_native.inc"\n#include "ui_local.inc"')
    main = one(main, "gp_panel(disp_grp == GP_AF_INFO || item_val == GP_AF_RESULT);",
               "gp_panel(disp_grp == GP_AF_INFO);")
    # Predicates have no need for every status read. Refresh on GET,
    # on the first FX child predicate and on explicit controls as before.
    main = one(main, "if (disp_grp == GP_LAB + GP_REPORT - GP_LIB) gp23_update_report();\n"
                     "        if (out_ret) *out_ret = gp_block",
               "if (disp_grp == GP_LAB + GP_REPORT - GP_LIB && !item_val) gp23_update_report();\n"
               "        if (out_ret) *out_ret = gp_block")
    # Selection indicators come from the actual setting at render time.
    pos = cancel.index("                    for (unsigned n=0; n<2; ++n) {\n                        unsigned row=12u+i*2u+n;")
    end = cancel.index("\n                }\n            }\n            return 1u;",pos)
    if "g_menu_str_pool[pos]" not in cancel[pos:end]:
        raise ValueError("Missing language marker assignment")
    cancel = cancel[:pos].rstrip() + cancel[end:]
    pos = font.index("extern const u16 *gfxp_ui25_lookup")
    end = font.index("    u32 ours = is_in_pro_arena(src);", pos)
    font = font[:pos] + '''extern u32 gfxp_ui26_text(const char *, u16 *);
#else
static u32 gfxp_ui26_text(const char *s, u16 *d) { (void)s; (void)d; return 0; }
#endif
u32 gfx_pro_hook_ascii_to_u16(const char *src, u16 *dst) {
    if (!src || !dst) return 0u;
    u32 converted = gfxp_ui26_text(src,dst);
    if (converted) return converted & 255u;
''' + font[end:]
    font = one(font, """    const u16 *zh = gfxp_ui25_lookup(s);
    if (zh) return zh[1] * (PRO_UI_EM / 3u);""",
               """    u32 converted = gfxp_ui26_text(s, (u16 *)0);
    if (converted) return converted >> 8;""")
    # A normal live-view event with no matching menu contact stays on
    # the original stock/TEST path. A registered contact keeps its owner,
    # including NOBODY after a menu closed. Never pass a stale menu tap.
    touch = one(touch, "    const uint32_t owner = pro_touch_ui_owner(st, ev_payload_ptr[0]);",
                """    const uint32_t which = pro_touch_find(st, ev_payload_ptr[0]);
    if (which > 1u && !now && !st->owner[0] && !st->owner[1] &&
        UI32(UI_TICK)-st->quiet >= UI_QUIET &&
        !g_pro_touch_next.list && !g_pro_touch_next.up) return;
    const uint32_t owner = which > 1u ? PRO_TOUCH_NOBODY :
        __atomic_load_n(&st->owner[which], __ATOMIC_ACQUIRE);""")
    # The three live rows use the newer label in LAB, not the obsolete
    # HALATION + level spelling. Bind to the strings that are actually shown.
    for level in ("LOW", "STD", "HIGH"):
        page = one(page, "'HALATION " + level + "':", "'RED HALO " + level + "':")
    page += "\n_ui25_names.update(" + repr(EXTRA) + ")\n"
    for p, code in zip(paths, (main,cancel,font,touch,page,extra)):
        p.write_text(code, encoding="utf8", newline="\n")
    assist=root/"payload/src/pro_live_assist.c"
    if not assist.exists(): return  # menu-only translation fixtures
    code=one(assist.read_text("utf8"),"""    /* Same sole drawing owner as peaks. Coordinates are local to one
     * sampling pass, never reused across changes of video geometry. */
    static uint16_t column[96];""","""    /* Only relative offsets survive a redraw. Never retain a frame address. */
    static uint16_t column[96];
    static u32 offsets[64], width, height, stride;""")
    code=one(code,"        if (last==set && now-sampled<6u) goto draw;","""        if (V.w!=width || V.h!=height || V.pitch!=stride) {
            last=0;
            if (!V.w || !V.h || !V.pitch) goto stamp;
            if (width!=V.w) {
                width=V.w;
                for (unsigned x=0;x<96;x++) column[x]=(((2*x+1)*width)/384)*4;
            }
            if (height!=V.h || stride!=V.pitch) {
                height=V.h; stride=V.pitch;
                for (unsigned y=0;y<64;y++) offsets[y]=(((2*y+1)*height)>>7)*stride;
            }
        }
        if (last==set && now-sampled<6u) goto draw;""")
    code=one(code,"            for (unsigned x=0;x<96;x++) column[x]=(((2*x+1)*V.w)/384)*4;\n","")
    code=one(code,"u32 row=V.lo+(((2*y+1)*V.h)>>7)*V.pitch;","u32 row=V.lo+offsets[y];")
    assist.write_text(code,encoding="utf8",newline="\n")
