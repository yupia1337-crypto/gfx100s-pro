"""Native GFX PRO page for YutingXu's 2.13 I.Q. menu arena.
SPDX-License-Identifier: GPL-2.0-only
"""
import struct

TABLE = struct.Struct("<4H6I")
SIZE = 5920
LAB = (('WALL LIBRARY', (('01', 'WALLPAPER 01'), ('02', 'WALLPAPER 02'), ('03', 'WALLPAPER 03'), ('04', 'WALLPAPER 04'), ('05', 'WALLPAPER 05'), ('06', 'WALLPAPER 06'), ('07', '07 RIDGE 07'), ('08', '08 RIDGE 08'), ('09', '09 RIDGE 09'), ('10', '10 RIDGE 10'), ('11', '11 RIDGE 11'), ('12', '12 RIDGE 12'), ('13', '13 RIDGE 13'), ('14', '14 RIDGE 14'), ('15', '15 RIDGE 15'))), ('WALL MOTION', (('STILL', 'STILL FRAME'), ('0.5 FPS', 'PLAY 0.5 FPS'), ('1 FPS', 'PLAY 1 FPS'), ('2 FPS', 'PLAY 2 FPS'), ('SNOW', 'SOFT SNOW'), ('ORBIT', 'ORBIT'))), ('DASHBOARD', (('OFF', 'IMAGE ONLY'), ('BAR', 'MINIMAL BAR'), ('DIAL', 'CLASSIC DIAL'), ('USER A', 'CUSTOM A'), ('USER B', 'CUSTOM B'))), ('DATE IMPRINT', (('OFF', 'NO DATE'), ('DOT', 'ORANGE DOT'), ('LED', 'AMBER LED'), ('WHITE', 'WHITE PRINT'), ('RED', 'VERTICAL RED'))), ('HALATION', (('OFF', 'HALATION OFF'), ('LOW', 'RED HALO LOW'), ('STD', 'RED HALO STD'), ('HIGH', 'RED HALO HIGH'))), ('BLOOM', (('OFF', 'BLOOM OFF'), ('LOW', 'BLOOM LOW'), ('STD', 'BLOOM STD'), ('HIGH', 'BLOOM HIGH'))), ('FX STATUS', (('SHOT', 'FX WAIT / PHOTO'), ('DATE', 'DATE -------- A'), ('LEVEL', 'H0 B0 DATE0 SET'), ('WALL', 'WALL01  WAITING'), ('PIPE', 'CLARITY -1  JPG'))))
OFF = (0x427, 0x429)    # localised I.Q. labels, short & long
GROUPS = (0x80D, 0x80E, 0x80F, 0x81F)
# Kind 0 uses property 1 for each row title and property 0 for the page header.
ROWS = (
    ("TOUCH SHUTTER", (OFF, ("TEST", "TEST / NO SHOT"), ("SHOT", "AF-S + ONE SHOT"), ("DIRECT", "TAP / DIRECT"))),
    ("HDF", (OFF, ("LOW", "WEAK"), ("STD", "STANDARD"), ("HIGH", "STRONG"))),
    ("SUB MONITOR", (OFF, ("IMAGE", "CUSTOM IMAGE"), ("NEG.", "INVERT IMAGE"))),
    ("OG 4:3 GUIDE", (("INFO", "MOVIE > MODE"), ("INFO", "COL 1 ROW 5/6"))),
)
KEYS = ("touch", "hdf", "shoulder", "video")
LUT, PARENT = 0x304, 0x34C
IQ = 0x0153BA48
TID = 1380       # after 1300..1355, 14 trial lists and at most 7 AF lists
SENTINEL = 0x7FFFFFFE
PANEL = (('LOOK --', 'LOOK / --- NONE'), ('L-J-R--', 'L- J- R--  ----'), ('I-- S--', 'I-- S-- REQ ---'), ('--W--A-', 'C-- WORK--  A--'), ('F-- B--', '1ERR--   BERR--'), ('G-- P--', 'GE-- GP-- WHY--'), ('T--H-V-', 'T--H-V- N-- G--'), ('---D--', 'BB ---- Q-- D--'))


def install(flags, elf, parent, source_lut, arena, arena_base,
            intern, write_arena, write_entry, write_props, row_e, row_p, panel_invert=True,
            hdf_label=None, touch_label=None, panel_label=None, touch_shoot=False):
    """Append a page after exactly three stock I.Q. pages. Each popup goes
    directly back to I.Q. No synthetic MENUCOM_ITEM directory is involved.
    """
    base = elf.syms["g_gfxp_tables"]
    end = base + SIZE
    if elf.sym_sizes["g_gfxp_tables"] != SIZE or base < arena_base or end > arena_base + len(arena):
        raise ValueError("GFX PRO table arena mismatch")
    if not flags or not set(flags) <= {*KEYS, "lut"}:
        raise ValueError("Empty or unknown feature menu")
    if parent != IQ:
        raise ValueError("I.Q. table not recognized")
    text = lambda s: intern(s) if isinstance(s, str) else s
    title = intern("GFX PRO")
    cursor = base

    def alloc(group, count, tid):
        nonlocal cursor
        t = cursor
        entries = t + TABLE.size
        if group == 0x80d and count == 4:
            if t != base:
                raise ValueError("Expected touch first")
            # alloc(0x82c,12) still writes its legacy entry sentinel at
            # +1152. Reserve the entire 13-entry array, including the sentinel.
            props = base + 1024 + TABLE.size + 13*8
            cursor = base + 256
            if entries + 5*8 > cursor or props + 5*48 > base + 1736:
                raise ValueError("Touch capacity")
        else:
            props = entries + 8 * (count + 1)
            cursor = props + (count + 1) * 48
        if cursor > end:
            raise ValueError("GFX PRO menu capacity exceeded")
        write_arena(t, TABLE.pack(93, 0, group, 0, 8, 0, parent, entries, props, tid))
        write_entry(entries + 8 * count, SENTINEL, 0)
        write_props(props + 48 * count, [0xFFFFFFFF]*12)
        return t, entries, props

    def link(i, value, name, child):
        write_entry(row_e + i * 8, value, child)
        write_props(row_p + i * 48, [title, intern(name)] + [0]*10)

    # Keep the existing LUT row ID, child table, status list and BACK target.
    order = ("touch", "video", "lut", "hdf", "shoulder")
    for i, key in enumerate(k for k in order if k in flags):
        if key == "lut":
            original = TABLE.unpack_from(arena, source_lut - arena_base)
            if original[:7] != (93, 0, 0x7D9, 0, 8, 0, parent) or original[9] != 1304:
                raise ValueError("Unexpected CUSTOM 3D LUT list")
            link(i, LUT, "CUSTOM / YUPIA", source_lut)
            continue
        j = KEYS.index(key)
        label, choices = ROWS[j]
        if key == "touch" and not touch_shoot:
            choices = choices[:2]
        if key == "shoulder":
            if not panel_invert:
                choices = choices[:2]
            if panel_label:
                label = panel_label
        if key == "hdf" and hdf_label:
            label = hdf_label
        if key == "touch" and touch_label:
            label = touch_label
        child, ce, cp = alloc(GROUPS[j], len(choices), TID+j+1)
        for v, (short, long) in enumerate(choices):
            write_entry(ce + 8*v, v, 0)
            write_props(cp + 48*v, [0, text(short), text(long)] + [0]*9)
        link(i, PARENT+j, label, child)
    if len(flags) != 5 or cursor != base+1024:
        raise ValueError("Expected all five original I.Q. controls")
    # Require dedicated, packed strings. Only the reserved readings in
    # these slots are mutable. Store one relative offset in the unused tail.
    child, ce, cp = alloc(0x82c, 12, 1386)
    # Keep every table start. Only the DIAG header points to a longer list.
    ui = elf.syms["g_ui25_menu"]
    if elf.sym_sizes["g_ui25_menu"] != 4280 or ui < arena_base or ui+4280 > arena_base+len(arena):
        raise ValueError("Menu translation allocation")
    ce, cp = ui, ui + 17*8
    write_arena(child+20, struct.pack("<II", ce, cp))
    write_entry(ce + 16*8, SENTINEL, 0)
    write_props(cp + 16*48, [0xFFFFFFFF]*12)

    tag = "DIAG 0.26.03"
    pool = elf.syms["g_menu_str_pool"]
    # Move the 59 existing records into an unused part of the text pool.
    labels = ["OFF ", "DISP", "BOTH", "NAT ", "POR4", "GOLD", "CINE", "V500",
              "FUJI", "MINE", "RA  ", "FC  ", "W+  ", "Y25 "]
    guide = bytearray()
    for code in range(59):
        selected = labels[code] if code < len(labels) else "----"
        ram = 54 <= code <= 58
        key = code-50 if ram else code
        if key in (1,2) or 4 <= key < len(labels):
            shown = ("USER" if key < 3 else labels[key] if key < 10 else
                     ("REAL","FCHR","WNEG")[key-10] if key < 13 else " Y25")
            suffix = str(key) if key < 10 else str(key-10) if key < 13 else "D"
            src = "RAM" if ram else "SD "
        else:
            shown, src, suffix = ("----" if code else "NONE"), "---", "-"
        guide.extend((selected + shown + src + suffix).encode("ascii"))
    if len(guide) != 708:
        raise ValueError("Unexpected DIAG lookup size")
    lookup = intern(guide.decode("ascii"))
    start = intern(tag) + len(tag) + 1
    if lookup < pool or start != lookup+722:
        raise ValueError("DIAG lookup must immediately precede the version title")
    for v, (short, long) in enumerate(PANEL):
        a, b = intern(short), intern(long)
        if (a != start + v*24 or b != a+len(short)+1 or len(short)!=(6 if v==7 else 7) or len(long)!=15):
            raise ValueError("Panel labels must be contiguous, distinct and fixed-size")
        write_entry(ce + 8*v, v, 0)
        write_props(cp + 48*v, [0, a, b] + [0]*9)
    if not 13 <= start-pool <= elf.sym_sizes["g_menu_str_pool"]-207:
        raise ValueError("Panel strings exceed the existing text pool")
    # The trailing 16 bytes belong to the DEV status, never to a command.
    status = intern("DEV MODE - ---%")
    if status != start + 191:
        raise ValueError("DEV status must be adjacent to the diagnostic readings")
    write_entry(ce + 8*8, 8, 0)
    write_props(cp + 48*8, [0, intern("DEV"), status] + [0]*9)
    for v, (short, long) in enumerate((
            ("P 50%", "PREVIEW 50%"),
            ("P 75%", "PREVIEW 75%"),
            ("P 100%", "PREVIEW 100%")), 9):
        write_entry(ce + 8*v, v, 0)
        write_props(cp + 48*v, [0, intern(short), intern(long)] + [0]*9)

    for v, (compact, label) in enumerate(_ui25_options, 12):
        write_entry(ce + 8*v, v, 0)
        write_props(cp + 48*v, [0, intern(compact), intern(label)] + [0]*9)
    link(5, 0x348, tag, child)
    write_arena(end-2, struct.pack("<H", start-pool))
    values = ('50%', '75%', '100%', '125%', '150%')
    child, ce, cp = alloc(0x82f, len(values), 1385)
    for v, name in enumerate(values):
        write_entry(ce + 8*v, v, 0)
        write_props(cp + 48*v, [0, intern(name), intern(name)] + [0]*9)
    link(6, 0x358, "LUT STRENGTH", child)
    if cursor != base+2152:
        raise ValueError("Unexpected PREVIEW table offset")
    child, ce, cp = alloc(0x82d, 6, 1387)
    for v, (short, long) in enumerate((
            ("SAFE", "S / SAFE"),
            ("A", "A / TONE CURVE"),
            ("B", "B / TONE + COLOR"),
            ("B120", "B / WAIT 120 MS"),
            ("B300", "B / WAIT 300 MS"),
            ("RESET", "RESET B 100%"),
    )):
        write_entry(ce + 8*v, v, 0)
        write_props(cp + 48*v, [0, intern(short), intern(long)] + [0]*9)
    link(7, 0x349, "PREVIEW", child)
    if cursor != base+2576 or cursor > end-2:
        raise ValueError("Unexpected PREVIEW table size")
    child, ce, cp = alloc(0x82e, 12, 1388)
    for k in range(11):
        amount = 20*(k-5)
        label = f"{amount:+d}" if amount else "0"
        write_entry(ce + 8*k, 5+k, 0)
        write_props(cp + 48*k, [0, intern(label), intern("DEHAZE "+label)] + [0]*9)
    auto_short = intern('AUTO')
    auto_text = intern('XMP AUTO ----')
    if not pool < auto_text <= pool + elf.sym_sizes["g_menu_str_pool"] - 14:
        raise ValueError("Invalid XMP AUTO label slot")
    write_entry(ce + 8*11, 16, 0)
    write_props(cp + 48*11, [0, auto_short, auto_text] + [0]*9)
    write_arena(end-6, struct.pack("<H", auto_text-pool))
    link(8, 0x359, "DEHAZE", child)
    if cursor != base+3336 or cursor > end-6:
        raise ValueError("Unexpected DEHAZE table size")
    haze = elf.syms["g_gfxp_haze"]
    if elf.sym_sizes["g_gfxp_haze"] != 374 or haze < arena_base or haze+374 > arena_base+len(arena):
        raise ValueError("Invalid DEHAZE calibration bounds")
    write_arena(haze, elf.read_va(haze, 374))

    report = []
    for k, (label, options) in enumerate(LAB):
        # Keep the original 6-row physical reserve before the motion list.
        child, ce, cp = alloc(2096+k, 6 if k==0 else len(options), 1389+k)
        if k==0:
            if len(options)!=15 or child!=base+3336:
                raise ValueError("Unexpected gallery offset")
            ce,cp=ui+3384,ui+3384+16*8
            write_arena(child+20,struct.pack("<II",ce,cp))
            write_entry(ce+15*8,SENTINEL,0)
            write_props(cp+15*48,[0xFFFFFFFF]*12)
        longs = [intern(v) for _, v in options]
        if k == len(LAB)-1:
            report = longs
            if (len(longs)!=5 or any(len(v)!=15 for _,v in options) or
                    any(p!=longs[0]+16*i for i,p in enumerate(longs)) or
                    not pool <= longs[0] <= pool+elf.sym_sizes['g_menu_str_pool']-80):
                raise ValueError("Expected five dedicated FX status slots")
        for i, (short, _) in enumerate(options):
            write_entry(ce + 8*i, i, 0)
            write_props(cp + 48*i, [0, intern(short), longs[i]] + [0]*9)
        link(9+k, 864+k, label, child)
    if cursor != base+5912 or cursor > end-6 or len(report)!=5:
        raise ValueError("Incomplete fifth I.Q. page")
    write_arena(end-4, struct.pack("<H", report[0]-pool))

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
    if len(data)>1216:
        raise ValueError("Translation table full")
    write_arena(ui+952,struct.pack("<%dH"%len(data),*data))
    if touch_shoot:
        if struct.unpack_from("<II",arena,base-arena_base+20)!=(base+32,base+1160):
            raise ValueError("Touch popup placement")
        for n, (brief, label) in enumerate(ROWS[KEYS.index("touch")][1]):
            if struct.unpack_from("<12I",arena,base-arena_base+1160+48*n)!=(0,text(brief),text(label))+(0,)*9:
                raise ValueError("Touch row overwritten")
        if struct.unpack_from("<12I",arena,base-arena_base+1160+4*48)!=(0xffffffff,)*12:
            raise ValueError("Touch properties overwritten")
    return 16

_ui25_options = (('EN', '* ENGLISH'), ('ZH', '- ZH-CN'), ('T OFF', '* MENU TOUCH OFF'), ('T ON', '- MENU TOUCH ON'))
_ui25_names = {'TOUCH SHUTTER': '触屏快门', 'CUSTOM / YUPIA': '自定义 / YUPIA', 'HDF (CLARITY -1)': '柔光 (清晰度-1)', 'WALLPAPER': '肩屏壁纸', 'LUT STRENGTH': '滤镜强度', 'PREVIEW': '滚动预览', 'DEHAZE': '去雾', 'WALL LIBRARY': '壁纸图库', 'WALL MOTION': '壁纸动效', 'DASHBOARD': '肩屏仪表', 'DATE IMPRINT': '日期印记', 'HALATION': '红晕', 'BLOOM': '泛光', 'FX STATUS': '效果状态', 'TEST': '测试', 'TEST / NO SHOT': '测试 不拍摄', 'SHOT': '拍摄', 'AF-S + ONE SHOT': '单次对焦拍一张', 'OG 4:3 GUIDE': 'OG 4:3 指引', 'INFO': '说明', 'MOVIE > MODE': '录像 > 摄像模式', 'COL 1 ROW 5/6': '第一列 第5或6行', '07 RIDGE 07': '07 山景 07', '08 RIDGE 08': '08 山景 08', '09 RIDGE 09': '09 山景 09', '10 RIDGE 10': '10 山景 10', '11 RIDGE 11': '11 山景 11', '12 RIDGE 12': '12 山景 12', '13 RIDGE 13': '13 山景 13', '14 RIDGE 14': '14 山景 14', '15 RIDGE 15': '15 山景 15', 'WEAK': '弱', 'LOW': '低', 'HIGH': '高', 'STD': '标准', 'STANDARD': '标准', 'STRONG': '强', 'IMAGE': '正色', 'CUSTOM IMAGE': '自定义图像', 'NEG.': '反色', 'INVERT IMAGE': '反色图像', 'OFF': '关', 'ON': '开', 'FILE LV': '仅显示', 'FILE ALL': '全应用', 'FILE / DISPLAY ONLY': '文件 仅显示', 'FILE / STILL + DISPLAY': '文件 拍摄和显示', 'NO CARD': '无卡', 'NO FILE': '无文件', 'BAD SIZE': '大小错', 'BAD FILE': '文件错', 'CUT OFF': '不完整', 'IO ERROR': '读写错', 'BUSY': '忙', 'LOADING': '读取中', 'SAFE': '安全', 'S / SAFE': 'S 安全模式', 'A / TONE CURVE': 'A 明度曲线', 'B / TONE + COLOR': 'B 明度和色彩', 'B / WAIT 120 MS': 'B 等待120毫秒', 'B / WAIT 300 MS': 'B 等待300毫秒', 'RESET': '重置', 'RESET B 100%': '重置为 B 100%', 'AUTO': '自动', 'STILL FRAME': '静止画面', 'STILL': '静止', 'SOFT SNOW': '飘雪', 'SNOW': '飘雪', 'ORBIT': '环绕', 'IMAGE ONLY': '仅图像', 'MINIMAL BAR': '简约参数栏', 'CLASSIC DIAL': '经典表盘', 'BAR': '参数栏', 'DIAL': '表盘', 'CUSTOM A': '自定义 A', 'CUSTOM B': '自定义 B', 'USER A': '用户A', 'USER B': '用户B', 'NO DATE': '不印日期', 'ORANGE DOT': '橙色点阵', 'AMBER LED': '琥珀数码', 'WHITE PRINT': '白色印字', 'VERTICAL RED': '红色竖排', 'DOT': '点阵', 'WHITE': '白色', 'RED': '红色', 'DATE': '日期', 'WALL': '壁纸', 'PIPE': '处理', 'LEVEL': '档位', '- ZH-CN': '- 简体中文', '* MENU TOUCH OFF': '* 菜单触控关', '- MENU TOUCH ON': '- 菜单触控开', 'HALATION OFF': '红晕关', 'RED HALO LOW': '红晕低', 'RED HALO STD': '红晕标准', 'RED HALO HIGH': '红晕高', 'BLOOM OFF': '泛光关', 'BLOOM LOW': '泛光低', 'BLOOM STD': '泛光标准', 'BLOOM HIGH': '泛光高', 'WALLPAPER 01': '壁纸 01', 'WALLPAPER 02': '壁纸 02', 'WALLPAPER 03': '壁纸 03', 'WALLPAPER 04': '壁纸 04', 'WALLPAPER 05': '壁纸 05', 'WALLPAPER 06': '壁纸 06', 'DEHAZE -100': '去雾 -100', 'DEHAZE -80': '去雾 -80', 'DEHAZE -60': '去雾 -60', 'DEHAZE -40': '去雾 -40', 'DEHAZE -20': '去雾 -20', 'DEHAZE 0': '去雾 0', 'DEHAZE +20': '去雾 +20', 'DEHAZE +40': '去雾 +40', 'DEHAZE +60': '去雾 +60', 'DEHAZE +80': '去雾 +80', 'DEHAZE +100': '去雾 +100', 'PLAY 0.5 FPS': '每秒0.5帧', 'PLAY 1 FPS': '每秒1帧', 'PLAY 2 FPS': '每秒2帧', 'PREVIEW 50%': '预览 50%', 'PREVIEW 75%': '预览 75%', 'PREVIEW 100%': '预览 100%'}

_ui25_names.update({'T ON': '触控开', 'T OFF': '触控关', 'DEV': '预览', 'ZH': '中文', '3D OFF': '三维关', 'LV 3D-': '取景限', 'JPG 3D-': '照片限', 'P 50%': '预50%', 'P 75%': '预75%', 'P 100%': '预100%', '0.5 FPS': '0.5帧', '1 FPS': '1帧', '2 FPS': '2帧'})
