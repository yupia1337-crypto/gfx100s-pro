"""0.26.01. Keep a DOTLCD-owned shutdown frame across menu and card teardown."""
from resident import R34,require
from layout import APP, change
import importlib.util,struct
SITE=0x12efab0
SUBMIT=0x124bef0

def branch(dest):
    delta=dest-SITE-8
    require(delta%4==0 and -(1<<25)<=delta<(1<<25),'panel range')
    return 0xeb000000 | ((delta//4)&0xffffff)

def symbols(job):
    spec=importlib.util.spec_from_file_location('panel_elf',R34/'scripts/compile.py')
    reader=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    return reader.elf_image(job/'kit/_build/gfx100s_pro_slot_a.elf')[2]

def install(stock,image,job,words):
    addr=symbols(job)['gfxp_panel_submit26']
    require(APP<=addr<APP+0x80000 and all(w['address']!=SITE for w in words),'panel entry owner')
    expect=struct.pack('<III',0xe3a01000,0xe1a00001,branch(SUBMIT))
    require(stock[SITE-8:SITE+4]==image[SITE-8:SITE+4]==expect,'stock parameter draw completion')
    require(image[SUBMIT:SUBMIT+100]==stock[SUBMIT:SUBMIT+100],'stock panel queue changed')
    struct.pack_into('<I',image,SITE,branch(addr))
    return dict(site=SITE,original=SUBMIT,entry=addr)

