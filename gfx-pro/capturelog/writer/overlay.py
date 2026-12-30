"""0.08.00 only: attach to the public card-files worker in an isolated source copy.
SPDX-License-Identifier: GPL-2.0-only
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FEATURES = ('card_files',)
MARKER = b'GFXPRO-CAPTURE-0.08.00\n'
DIRECTORY = 'GFXLOG'
FLAG = 'ENABLE.TXT'
LIMIT = 8192
FILE_BYTES = 1024
PROBES = 32
IDLE_MS = 2000


def apply(root):
    root = Path(root).absolute()
    src = root/'payload/src'
    protected = ('camera-lut','v2.1.1','gfx-pro/packages','gfx-pro/card','gfx-pro/personal',
                 'gfx-pro/requests','gfx-pro/history','gfx-pro/work/0.04.00','gfx-pro/work/0.05.00')
    if (not src.is_dir() or root.resolve()!=root or src.resolve()!=src or
            any(src.is_relative_to(REPO/p) for p in protected)):
        raise ValueError('Use an isolated source copy only')
    target=src/'pro_card_load.c'
    header=src/'gfxp_capture_event.h'
    include=src/'gfxp_capture_writer.inc'
    for p in (target,header,src/'pro_fn_bulb_snap.c',src/'pro_sd_ready.h',src/'pro_subject.c'):
        if p.resolve()!=p or not p.is_file() or p.stat().st_nlink!=1:
            raise ValueError(f'Expected independent public sources and event header: {p.name}')
    text=target.read_text('utf8')
    # Use only the screenshot driver's named constants, never the photo-open
    # wrapper for a write. Fail if a different upstream port is substituted.
    import re
    shot=(src/'pro_fn_bulb_snap.c').read_text('utf8')
    values={}
    for key in ('FS_SLOT_MAP_ADDR','FS_VTABLE_TBL_ADDR','FS_DRIVER_OPEN','FW_FS_WRITE','FS_MODE_CREATE_WRITE'):
        found=re.findall(r'^#define PRO_SCR_'+key+r'\s+((?:0x[0-9a-fA-F]+|[0-9]+)u)\b',shot,re.M)
        if len(found)!=1:
            raise ValueError('Screenshot file API changed: '+key)
        values[key]=found[0]
    if values['FS_MODE_CREATE_WRITE']!='3u' or 'PRO_SCR_FS_MODE_CREATE_WRITE);' not in shot:
        raise ValueError('Missing known create-only workflow')
    people=(src/'pro_subject.c').read_text('utf8')
    if not all(t in people for t in ('REG8(0x03381591u)','0x00E7D554u','REG32(at + 0x1Cu)','REG32(at + 0x2Cu)')):
        raise ValueError('USB / two free places check not available for this build')
    markers=('MISSING = 6','static uint32_t ready(uint32_t drive)', 'TASK = 146',
             'static void work(void)', 'static void wake(void)', 'static uint32_t allowed(void)')
    if not all(t in text for t in markers):
        raise ValueError('Unrecognized card worker')
    start=text.index('uint32_t gfx_pro_card_receive(uint32_t queue, void *msg, uint32_t wait) {')
    end=text.index('\n}',start)
    block=text[start:end]
    recv='uint32_t rc = (uint32_t)MSG_RECEIVE(queue, msg, wait);'
    if block.count(recv)!=1 or block.count('    work();')!=2 or '->id != WAKE' not in block:
        raise ValueError('Install the 0.04.00 LUT overlay before the capture writer')
    block=block.replace('    work();','    gfxp_log_work();').replace(
        recv,'wait = gfxp_log_wait(wait);\n    '+recv)
    body=(HERE/include.name).read_text('utf8')
    if (MARKER.decode('ascii').strip() not in body or f'LOG_LIMIT = {LIMIT}' not in body or
            f'LOG_PROBES = {PROBES}' not in body or f'LOG_IDLE_MS = {IDLE_MS}' not in body or
            f'LOG_FILE_BYTES = {FILE_BYTES}' not in body):
        raise ValueError('Writer and integration constants disagree')
    generated=''.join('#define LOG_'+key+' '+value+'\n' for key,value in values.items())
    with include.open('x',encoding='utf8',newline='\n') as f:
        f.write(generated+body)
    target.write_text(text[:start]+'#include "gfxp_capture_writer.inc"\n\n'+block+text[end:],
                      encoding='utf8',newline='\n')

