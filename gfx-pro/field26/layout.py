"""0.26.00 • a single resident PRO application coexisting with the stock-format modules.
Link B as a host control only. Nothing is ever loaded at the control addresses.
SPDX-License-Identifier: GPL-2.0-only
"""
from pathlib import Path
import re

MENU, LUT, APP, SCRATCH = 0xfc0000, 0xfe0000, 0xe90000, 0xde0000
# RAM actually owned by PRO. No allocation in the stock language / font ranges.
LIVE = {
    0x898000:0x1000, 0x899000:0xc00, 0x899c00:0x200,
    0x89a000:0x5000, 0x89f000:0x700, 0xda0000:0x40000,
    MENU:0x20000, APP:0x80000,
}
ZERO = {LUT:0x10000, SCRATCH:0x20000}
CONTROL = (0x1000000,0x1100000)

def change(file, edits):
    original=file.read_text('utf8')
    for old,new in edits:
        if original.count(old)!=1:
            raise ValueError(f'Expected one {old} in {file.name}, got {original.count(old)}')
        original=original.replace(old,new)
    file.write_text(original,'utf8')

def apply(root):
    p=root/'packer'
    src=root/'payload/src'
    # Cinema's chroma entry includes the displaced PUSH, then rejoins stock.
    # Preserve both the RA implementation and PRO's optional post-stage.
    change(src/'pro_natcolor_convert.c', [
        ('    if (!look) return ((stage *)gfx_pro_tramp_natcolor_chroma)(cfg, out);',
         '''    if (!look && cfg && cfg[0x5a] == 13u)
        return ((stage *)0x01f28300u)(cfg, out);
    if (!look) return ((stage *)gfx_pro_tramp_natcolor_chroma)(cfg, out);''')])
    values=dict(MENU_ARENA_ADDR=MENU,MENU_ARENA_BASE=MENU,MENU_ARENA_LIMIT=LUT,
                FSIM_LUT_ADDR=LUT,FSIM_LUT_LIMIT=LUT+65536,SLOT_A_BASE=APP,
                ROOM_SHARED_BASE=SCRATCH,SLOT_A_PHYS_SIZE=0x90000,
                SLOT_B_BASE=CONTROL[0],ROOM_B_BASE=CONTROL[1])
    for name in (root/'features.py',p/'menu_builder.py',p/'build_payload.py'):
        t=name.read_text('utf8')
        for key,value in values.items():
            t=re.sub(rf'^{key} = 0x[0-9a-fA-F_]+',f'{key} = 0x{value:08X}',t,flags=re.M)
        name.write_text(t,'utf8')
    change(p/'build_payload.py',[
        ('if MENU_ARENA_ADDR <= v < IMMUTABLE_LIMIT}', 'if (MENU_ARENA_ADDR <= v < FSIM_LUT_LIMIT or STAGING_BASE_ADDR <= v < IMMUTABLE_LIMIT)}'),
        ('disp_raw, 0x400 + i * 4, va_b)', 'disp_raw, 0x400 + i * 4, va_a)')])
    # Keep both dispatch pages pinned to A. Host-only B is neither selected nor installable.
    for name in ('pro_ab_slots.h','pro_rtos_trampolines.S'):
        file=src/name
        t=file.read_text('utf8')
        for key,value in dict(PRO_AB_MENU_ARENA_BASE=MENU,PRO_AB_MENU_ARENA_END=LUT,
                              PRO_AB_FSIM_LUT_BUF_BASE=LUT,PRO_AB_SLOT_A_BASE=APP,
                              PRO_AB_SLOT_A_PHYS_SIZE=0x90000,PRO_AB_SLOT_B_BASE=APP).items():
            t=re.sub(rf'((?:#define |\.equ ){key},?\s+)0x[0-9a-fA-F]+',rf'\g<1>0x{value:08x}',t)
        file.write_text(t,'utf8')
    change(src/'pro_ab_slots.h',[('addr >= PRO_AB_MENU_ARENA_BASE && addr < 0x008A0000u',
        '(addr >= PRO_AB_MENU_ARENA_BASE && addr < PRO_AB_FSIM_LUT_BUF_END) || (addr >= 0x00898000u && addr < 0x008A0000u)')])
    change(src/'pro_rtos_trampolines.S',[('gfx_pro_ab_commit_cb:\n',
        'gfx_pro_ab_commit_cb:\n    mov r0, #PRO_AB_ERR_BAD_SLOT  /* single resident application */\n    bx lr\n')])
    change(src/'pro_room.h',[('PRO_ROOM_SHARED_BASE  0x00F00000u','PRO_ROOM_SHARED_BASE  0x00DE0000u')])
    change(src/'pro_ui_font_icons.h',[('PRO_UI_ARENA_START          0x00860000u','PRO_UI_ARENA_START          0x00898000u'),
         ('PRO_UI_SLOT_A_START         0x00E80000u','PRO_UI_SLOT_A_START         0x00E90000u'),
         ('PRO_UI_SLOT_A_END           0x00F20000u','PRO_UI_SLOT_A_END           0x00F10000u'),
         ('PRO_UI_SLOT_B_START         0x00F80000u','PRO_UI_SLOT_B_START         0x00FC0000u'),
         ('PRO_UI_SLOT_B_END           0x01000000u','PRO_UI_SLOT_B_END           0x00FE0000u')])
    for name in ('pro_menu_cancel.inc','pro_display_touch_60hz.c','pro_native_menus.c','pro_ui_font_icons.c'):
        file=src/name
        t=file.read_text('utf8')
        t=re.sub(r'(\w+) >= 0x00860000u && \1 < 0x0089F000u',
            r'(\1 >= 0x00FC0000u && \1 < 0x00FE0000u) || (\1 >= 0x0089A000u && \1 < 0x0089F000u)',t)
        file.write_text(t,'utf8')
    # Capture the checked application before the previous HYB2 packer.
    # Its copy/clear records were designed for a different memory map.
    change(root/'patch.py',[('        overlay = ModOverlay(regions=regions, edits=edits)', '''
        from dataclasses import asdict
        inventory = []
        for region in regions:
            if region.address in (0x1000000, 0x1100000):
                continue
            (out_dir / region.name).write_bytes(region.data)
            inventory.append(dict(file=region.name, address=region.address, size=len(region.data)))
        metadata = dict(regions=inventory, words=[asdict(e) for e in edits],
                        room=payload.room_used, scratch=payload.room_shared_used, features=enabled,
                        menu=payload.menu_arena_size, lut=payload.fsim_lut_size,
                        shared=payload.shared_state_size, arm_symbols=payload.audited_a)
        (out_dir/"resident.json").write_text(json.dumps(metadata,indent=2),"utf8")
        print("PASS resident application + host control link")
        return 0
''')])
