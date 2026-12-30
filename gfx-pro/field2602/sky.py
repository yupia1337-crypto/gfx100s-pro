"""GFX PRO 0.26.02: one personal SD look with the original Y25 identity.

The live menu and staging slot use 13. GP/BB have no package version field
and keep using the historical Y25 number 37. Only the serializer translates.
"""
from pathlib import Path
import re

FEATURES = ()
SLOT, WIRE, HAZE = 13, 37, -9
NAME = "Y25 SKY BLOCKS"


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unexpected SKY source near " + old[:72])
    return text.replace(old, new)


def block(text, start, stop):
    a = text.index(start)
    return text[a:text.index(stop, a)]


def paths(text):
    text = once(text, "PRO_NAMED_LIMIT = 52u", "PRO_NAMED_LIMIT = 14u")
    old = block(text, "/* A C compound literal", "\n#endif")
    if "value - PRO_YUPIA_FIRST + 1u" not in old:
        raise ValueError("Missing old personal path generator")
    return once(text, old, r'''/* Only external GP/BB readers retain the 39-look numbering.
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
}''')


def native(text):
    old = block(text, "    /* SD-only personal looks, values 13..51. */", "\n};")
    rows = re.findall(r'^    \{ "Y(\d\d)", "([^"]+)" \},$', old, re.M)
    if [int(v) for v, _ in rows] != list(range(1, 40)) or rows[24][1] != NAME:
        raise ValueError("Unexpected personal catalog")
    text = once(text, old, '    { "Y25", "Y25 SKY BLOCKS" },')
    text = once(text, "PRO_YUPIA_FIRST == 13u && PRO_NAMED_LIMIT == 52u",
                "PRO_YUPIA_FIRST == 13u && PRO_NAMED_LIMIT == 14u")
    # Keep RA, FC, W+ in the menu as independent shortcut values.
    # Y25 is the final selectable choice. Status-only leaves follow it.
    text, n = re.subn(r'(\{ PRO_MENU_CUSTOM_3D_LUT, GP_FILM_ACTION(?:\+[12]u)?, +)0xFFu,',
                      r'\g<1>PRO_YUPIA_FIRST,', text)
    if n != 3:
        raise ValueError("Expected three SD film shortcuts")
    return text


def builder(text):
    text = once(text, "(52, 259, 0x7D9, 311)", "(14, 259, 0x7D9, 273)")
    old = block(text, "            for v in range(13, 52):", "            options = [v for v in options")
    text = once(text, old, '''            if k_opts[opt_offset + 13] != ("Y25", "Y25 SKY BLOCKS"):
                raise ValueError("Expected Y25 as the only personal SD look")
''')
    return once(text, "        for value in options:\n            listed += ",
                '''        if m == 4 and 13 not in options:
            # A build without SD looks must not swallow the existing shortcuts.
            extras = [(v, 0xff if pos == 13 else pos, s, l) for v, pos, s, l in extras]
        for value in options:
            listed += ''')


def page(text):
    # Keep all 59 fixed-width DIAG records in place, including RAM 54..58.
    text = once(text, '] + [f"Y{i:02} " for i in range(1,40)]', ', "Y25 "]')
    text = once(text, 'labels[code] if code < 52', 'labels[code] if code < len(labels)')
    text = once(text, '4 <= key <= 51:', '4 <= key < len(labels):')
    return once(text, 'else f" Y{key-12:02}"', 'else " Y25"')


def lut(text):
    amounts = block(text, "    static const int8_t amount[] = {", "};")
    values = list(map(int, amounts.split("{")[1].split(",")))
    if len(values) != 39 or values[WIRE - SLOT] != HAZE:
        raise ValueError("Y25 XMP dehaze is not the expected -9")
    text = once(text, amounts, "    static const int8_t amount[] = {" + str(HAZE))
    old = block(text, "/* BB kind 7 carries no group.", "\n#endif")
    if "value == PRO_FSIM_VAL_USER_CUBE_LUT ? 52u : value" not in old:
        raise ValueError("Unexpected BB card key")
    return once(text, old, '''/* USER.CUBE remains 35; old Y23 key 52 is accepted by the reader only. */
static uint32_t gp_lut_wire(uint32_t group, uint32_t value) {
    return group == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT ? pro_named_wire(value) : value;
}''')


def observe(text):
    text = once(text, '#include "pro_native_menus.h"', '#include "pro_native_menus.h"\n#include "pro_named_lut.h"')
    text = once(text, "value-13u>=39u &&", "value!=PRO_YUPIA_FIRST &&")
    text = once(text, "!(stage>=3u && stage<=6u && value-0x91u<3u)) return;",
                """!(stage>=3u && stage<=6u && value-0x91u<3u)) return;
        value=pro_named_wire(value);""")
    return once(text, "if (lut<=51u && lut!=3u) gfxp_bb_note(GFXP_BB_FILTER,2,lut);",
                "if (lut<PRO_NAMED_LIMIT && lut!=3u) gfxp_bb_note(GFXP_BB_FILTER,2,pro_named_wire(lut));")


def capture(text):
    text = once(text, '#include "pro_native_menus.h"', '#include "pro_native_menus.h"\n#include "pro_named_lut.h"')
    text = once(text, "(lut>=4u && lut<=51u)", "pro_named_slot(lut)")
    text = once(text, "(e.lut>=4u && e.lut<=51u)", "pro_named_slot(e.lut)")
    text = once(text, "e->lut-13u<39u", "e->lut==PRO_YUPIA_FIRST")
    return once(text, "l='Y'; s='0'+(e->lut-12u)/10u; f='0'+(e->lut-12u)%10u;",
                "l='Y'; s='2'; f='5';")


def writer(text):
    text = once(text, '#include "gfxp_capture_event.h"', '#include "gfxp_capture_event.h"\n#include "pro_named_lut.h"')
    text = once(text, "(e->lut>=4u && e->lut<=51u)", "pro_named_slot(e->lut)")
    return once(text, "if (known) log_num(e->lut);", "if (known) log_num(pro_named_wire(e->lut));")


def panel(text):
    text = once(text, 'if (v > 51u || v == 3u) return "--";', 'if (v > 13u || v == 3u) return "--";')
    return once(text, """            if (v < 13u) return names[v];
            buf[0] = 'Y'; p23_pair(buf+1,v-12u); buf[3] = 0;
            return buf;""", '            return v == 13u ? "Y25" : names[v];')


def local(text):
    # The fixed bilingual dictionary uses 1022/1024 words. Use the existing
    # precise long-label fallback, leaving all short codes and DIAG text alone.
    anchor = '    if (off+7u<=sizeof(g_menu_str_pool) && ui26_starts(s,"DIRECT") && !s[6])'
    return once(text, anchor, '''    if (off+15u<=sizeof(g_menu_str_pool) && ui26_starts(s,"Y25 SKY BLOCKS") && !s[14])
        ui26_wordout(&b,u"Y25 蓝天建筑");
    else ''' + anchor.lstrip())


def diag(text):
    text = once(text, "v < 52u ? v : 52u", "v < PRO_NAMED_LIMIT ? v : 52u")
    return once(text, "choice >= 52u ||", "choice >= PRO_NAMED_LIMIT ||")


EDITS = {
    "packer/menu_builder.py": builder,
    "packer/gfxp_page.py": page,
    "payload/src/pro_named_lut.h": paths,
    "payload/src/pro_native_menus.c": native,
    "payload/src/gfxp_lut.inc": lut,
    "payload/src/gfxp_observe.c": observe,
    "payload/src/gfxp_capture_event.c": capture,
    "payload/src/gfxp_capture_writer.inc": writer,
    "payload/src/pro_menu_cancel.inc": diag,
    "payload/src/wall_panel.h": panel,
    "payload/src/ui_local.inc": local,
    "payload/src/pro_card_load.c": lambda s: once(s, "RA, FC, W+ and Y01..39", "RA, FC, W+ and Y25"),
}
TARGETS = tuple(EDITS)


def apply(src: Path):
    src = Path(src).resolve(strict=True)
    if src.parent.name == "run-20261230-165143-583560" or (src.parent / "kit").exists():
        raise ValueError("Expected an unbuilt working copy")
    plan = {}
    for name, edit in EDITS.items():
        path = src / name
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("Expected a private source file " + name)
        data = edit(path.read_text("utf8"))
        if path.suffix == ".py":
            compile(data, name, "exec")
        plan[path] = data
    for path, data in plan.items():
        path.write_text(data, encoding="utf8", newline="\n")
