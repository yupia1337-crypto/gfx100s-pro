"""GFX PRO 0.25.00. Native UTF-16 labels and the existing menu-touch engine."""
from pathlib import Path

FEATURES = ()
TARGETS = ("payload/src/pro_native_menus.c", "payload/src/gfxp_native.inc",
           "payload/src/pro_menu_cancel.inc", "payload/src/pro_ui_font_icons.c",
           "packer/gfxp_page.py", "features.py")
EXTRA_SITES = ("tp_menu_gate",)
OPTIONS = (("EN", "* ENGLISH"), ("ZH", "- ZH-CN"),
           ("T OFF", "* MENU TOUCH OFF"), ("T ON", "- MENU TOUCH ON"))
ZH = {
    "TOUCH SHUTTER": "触屏快门", "OPEN GATE 4:3": "全开画幅 4:3",
    "CUSTOM / YUPIA": "自定义 / YUPIA", "HDF (CLARITY -1)": "柔光 (清晰度-1)",
    "WALLPAPER": "肩屏壁纸", "LUT STRENGTH": "滤镜强度", "PREVIEW": "滚动预览",
    "DEHAZE": "去雾", "WALL LIBRARY": "壁纸图库", "WALL MOTION": "壁纸动效",
    "DASHBOARD": "肩屏仪表", "DATE IMPRINT": "日期印记", "HALATION": "红晕",
    "BLOOM": "泛光", "FX STATUS": "效果状态", "TEST": "测试", "TEST / NO SHOT": "测试 不拍摄",
    "SHOT": "拍摄", "AF-S + ONE SHOT": "单次对焦拍一张", "ADD 2880x2160": "增加 2880x2160",
    "WEAK": "弱", "LOW": "低", "HIGH": "高", "STD": "标准", "STANDARD": "标准",
    "STRONG": "强", "IMAGE": "正色", "CUSTOM IMAGE": "自定义图像", "NEG.": "反色",
    "INVERT IMAGE": "反色图像", "OFF": "关", "ON": "开", "FILE LV": "仅显示",
    "FILE ALL": "全应用", "FILE / DISPLAY ONLY": "文件 仅显示",
    "FILE / STILL + DISPLAY": "文件 拍摄和显示", "NO CARD": "无卡", "NO FILE": "无文件",
    "BAD SIZE": "大小错", "BAD FILE": "文件错", "CUT OFF": "不完整", "IO ERROR": "读写错",
    "BUSY": "忙", "LOADING": "读取中", "SAFE": "安全", "S / SAFE": "S 安全模式",
    "A / TONE CURVE": "A 明度曲线", "B / TONE + COLOR": "B 明度和色彩",
    "B / WAIT 120 MS": "B 等待120毫秒", "B / WAIT 300 MS": "B 等待300毫秒",
    "RESET": "重置", "RESET B 100%": "重置为 B 100%", "AUTO": "自动",
    "STILL FRAME": "静止画面", "STILL": "静止", "SOFT SNOW": "飘雪", "SNOW": "飘雪",
    "ORBIT": "环绕", "IMAGE ONLY": "仅图像", "MINIMAL BAR": "简约参数栏",
    "CLASSIC DIAL": "经典表盘", "BAR": "参数栏", "DIAL": "表盘", "CUSTOM A": "自定义 A",
    "CUSTOM B": "自定义 B", "USER A": "用户A", "USER B": "用户B", "NO DATE": "不印日期",
    "ORANGE DOT": "橙色点阵", "AMBER LED": "琥珀数码", "WHITE PRINT": "白色印字",
    "VERTICAL RED": "红色竖排", "DOT": "点阵", "WHITE": "白色", "RED": "红色",
    "DATE": "日期", "WALL": "壁纸", "PIPE": "处理", "LEVEL": "档位",
    "- ZH-CN": "- 简体中文", "* MENU TOUCH OFF": "* 菜单触控关", "- MENU TOUCH ON": "- 菜单触控开",
}
for name, cn in (("HALATION", "红晕"), ("BLOOM", "泛光")):
    for level in ("OFF", "LOW", "STD", "HIGH"):
        ZH[name + " " + level] = cn + ZH[level]
for n in range(1, 7):
    ZH[f"WALLPAPER {n:02}"] = f"壁纸 {n:02}"
for n in range(-100, 101, 20):
    v = f"{n:+}" if n else "0"
    ZH["DEHAZE " + v] = "去雾 " + v
for v in ("0.5", "1", "2"):
    ZH[f"PLAY {v} FPS"] = f"每秒{v}帧"
for n in (50, 75, 100):
    ZH[f"PREVIEW {n}%"] = f"预览 {n}%"

_TABLE = '''
/* The first 952 bytes house 16 DIAG choices and their terminator.
 * The remaining 2048 are relative string offsets and bounded UTF-16. */
__attribute__((used)) uint16_t g_ui25_menu[1500] PRO_MENU_TABLES_SEC;
static uint8_t ui25_settings[2];  /* English, stock menu touch at startup */
const uint16_t *gfxp_ui25_lookup(const char *src) {
    if (!__atomic_load_n(ui25_settings, __ATOMIC_RELAXED)) return 0;
    uintptr_t off = (uintptr_t)src - (uintptr_t)g_menu_str_pool;
    const uint16_t *index = g_ui25_menu + 476;
    unsigned lo = 0u, hi = index[0];
    if (off >= sizeof(g_menu_str_pool) || hi > 160u) return 0;
    while (lo < hi) {
        unsigned m = (lo + hi) / 2u, k = index[1u + m*2u];
        if (k < off) lo = m + 1u;
        else if (k > off) hi = m;
        else {
            unsigned at = index[2u + m*2u];
            if (at < 1u + 2u*index[0] || at > 1022u || !index[at] ||
                index[at] > 32u || index[at] > 1022u - at) return 0;
            return index + at;
        }
    }
    return 0;
}
'''

_COMMIT = '''
        if (disp_grp == GP_AF_INFO && item_val >= 12u) {
            if (!s_store_depth && CANCEL_OPEN && cancel_task() == UI_TASK &&
                CANCEL_LIST == (uintptr_t)(g_gfxp_tables+1024)) {
                gp_waiting = 0u;
                if (item_val < 16u && CANCEL_EVENT == EV_OK) {
                    unsigned i = (item_val-12u)/2u;
                    __atomic_store_n(ui25_settings+i, (uint8_t)(item_val&1u), __ATOMIC_RELEASE);
                    for (unsigned n=0; n<2; ++n) {
                        unsigned row=12u+i*2u+n;
                        const uint16_t *pr = g_ui25_menu+17u*4u+row*24u+4u;
                        uint32_t a = pr[0] | ((uint32_t)pr[1]<<16);
                        uintptr_t pos = a-(uintptr_t)g_menu_str_pool;
                        if (pos < sizeof(g_menu_str_pool) &&
                            (g_menu_str_pool[pos]=='*' || g_menu_str_pool[pos]=='-'))
                            g_menu_str_pool[pos] = row == item_val ? '*' : '-';
                    }
                }
            }
            return 1u;
        }'''

_PACK = '''
    # Keep every table start. Only the DIAG header points to a longer list.
    ui = elf.syms["g_ui25_menu"]
    if elf.sym_sizes["g_ui25_menu"] != 3000 or ui < arena_base or ui+3000 > arena_base+len(arena):
        raise ValueError("Menu translation allocation")
    ce, cp = ui, ui + 17*8
    write_arena(child+20, struct.pack("<II", ce, cp))
    write_entry(ce + 16*8, SENTINEL, 0)
    write_props(cp + 16*48, [0xFFFFFFFF]*12)
'''

_PACK_END = '''
    for v, (compact, label) in enumerate(_ui25_options, 12):
        write_entry(ce + 8*v, v, 0)
        write_props(cp + 48*v, [0, intern(compact), intern(label)] + [0]*9)
'''

_PACK_WORDS = '''
    # The dictionary references existing ASCII strings only. Never relocate
    # mutable status words or substitute a picture profile with a translation.
    rows = sorted((intern(k)-pool, k, val) for k, val in _ui25_names.items())
    size = 1 + len(rows)*2
    data = [len(rows)]
    glyphs = []
    if len(rows) > 160:
        raise ValueError("Too many bilingual entries")
    for offset, key, value in rows:
        if not (0 <= offset < elf.sym_sizes["g_menu_str_pool"] and
                0 < len(value) <= min(32,len(key)) and all(0 < ord(c) < 65536 for c in value)):
            raise ValueError("Translation outside label capacity: "+key)
        # Store the advance in thirds of the 36-unit em. This keeps the
        # adjacent length and advance fields small and is lossless.
        advance = sum(3 if ord(c)>127 else 1 if c==" " else 2 for c in value)
        if 12*advance > 340:
            raise ValueError("Translation too wide: "+key)
        data.extend((offset, size + len(glyphs)))
        glyphs.extend((len(value),advance,*map(ord,value)))
    data.extend(glyphs)
    if len(data)>1024:
        raise ValueError("Translation table full")
    write_arena(ui+952,struct.pack("<%dH"%len(data),*data))
'''


def apply(src: Path):
    paths = [src / t for t in TARGETS]
    main, native, cancel, font, page, feat = [p.read_text("utf8") for p in paths]
    if feat.count('HookSpec("tp_menu_gate", "touch_exif",') != 1:
        raise ValueError("Expected the stock menu touch definition")

    def one(s, old, new):
        if s.count(old) != 1:
            raise ValueError("Unexpected native menu source: " + old[:60])
        return s.replace(old, new)

    # In this profile the 4032-byte fold scratch area has no occupants.
    # Partition it explicitly: the packer's existing symbol-size check still
    # guards every folded list and will reject any overlap, even in a new build.
    main = one(main, "g_fold_space[72u * 14u]", "g_fold_space[72u * 14u - 750u]")
    decl = "static uint32_t          g_menu_str_used                      PRO_MENU_TABLES_SEC;"
    main = one(main, decl, decl + _TABLE)
    main = one(main, "sizeof(g_menu_str_used) <= PRO_MENU_ARENA_CAP",
               "sizeof(g_menu_str_used) + sizeof(g_ui25_menu) <= PRO_MENU_ARENA_CAP")
    main = one(main, '#include "pro_ui_font_icons.h"',
               '#include "pro_ui_font_icons.h"\n#include "pro_display_touch_60hz.h"')
    main = one(main, "    return gfx_pro_native_menus_get_val(PRO_MENU_TOUCH_IN_MENUS);", '''
#if defined(__arm__)
    return __atomic_load_n(ui25_settings+1, __ATOMIC_ACQUIRE) &&
           *(volatile const uint8_t *)(uintptr_t)PRO_TP_ENABLE_BYTE_ADDR;
#else
    return gfx_pro_native_menus_get_val(PRO_MENU_TOUCH_IN_MENUS);
#endif''')
    native = one(native, "GP_DIAG_COUNT = 12", "GP_DIAG_COUNT = 16")
    where = "        if (gp_info(disp_grp)) gp_preview_update(disp_grp, item_val, 0u);"
    cancel = one(cancel, where, _COMMIT + "\n" + where)
    # Don't recompute all 15 readings for the PREVIEW predicate or gate.
    # Pending choice resolution must still run before returning.
    main = one(main, "static void gp_panel(void);", "static void gp_panel(unsigned read);")
    if main.count("        gp_panel();") != 3:
        raise ValueError("DIAG call sites changed")
    main = main.replace("        gp_panel();", "        gp_panel(disp_grp == GP_AF_INFO || item_val == GP_AF_RESULT);", 1)
    main = main.replace("        gp_panel();", "        gp_panel(disp_grp == GP_AF_INFO);", 1)
    main = main.replace("        gp_panel();", "        gp_panel(0u);")
    cancel = one(cancel, "static void gp_panel(void) {\n", "static void gp_panel(unsigned read) {\n")
    cancel = one(cancel, "    if (child && s_panel_open) return;\n    s_panel_open = 0u;",
                 "    if (child && s_panel_open) return;\n    s_panel_open = 0u;\n    if (!read) return;")
    cancel = one(cancel, "if (disp_grp == GP_AF_INFO) gp_panel();", "if (disp_grp == GP_AF_INFO) gp_panel(1u);")
    cancel = one(cancel, "static void gp_panel(void) {}", "static void gp_panel(unsigned read) { (void)read; }")
    anchor = "u32 gfx_pro_hook_ascii_to_u16(const char *src, u16 *dst) {"
    font = one(font, anchor, '''#if defined(__arm__) && !defined(PRO_UI_HOST_TEST)
extern const u16 *gfxp_ui25_lookup(const char *);
#else
static const u16 *gfxp_ui25_lookup(const char *s) { (void)s; return 0; }
#endif
''' + anchor)
    font = one(font, "    u32 ours = is_in_pro_arena(src);", '''    const u16 *zh = gfxp_ui25_lookup(src);
    if (zh) {
        for (u32 i=0; i<zh[0]; ++i) dst[i] = zh[i+2];
        if (dst[0]=='*' || dst[0]=='-') dst[0]=(u8)src[0];
        dst[zh[0]]=0;
        return zh[0];
    }
    u32 ours = is_in_pro_arena(src);''')
    font = one(font, "    *lines = 1u;", """    *lines = 1u;
    const u16 *zh = gfxp_ui25_lookup(s);
    if (zh) return zh[1] * (PRO_UI_EM / 3u);""")
    page = one(page, "    child, ce, cp = alloc(0x82c, 12, 1386)",
               "    child, ce, cp = alloc(0x82c, 12, 1386)" + _PACK)
    page = one(page, "    link(5, 0x348, tag, child)", _PACK_END+"    link(5, 0x348, tag, child)")
    page = one(page, "    return 16\n", _PACK_WORDS + "    return 16\n")
    page += f"\n_ui25_options = {OPTIONS!r}\n_ui25_names = {ZH!r}\n"
    # The existing menu input remains at its original site with its own guard.
    feat = one(feat, 'HookSpec("tp_menu_gate", "touch_exif", "branch", ',
               'HookSpec("tp_menu_gate", "menus", "branch", ')
    for path, code in zip(paths, (main, native, cancel, font, page, feat)):
        path.write_text(code, encoding="utf8", newline="\n")
