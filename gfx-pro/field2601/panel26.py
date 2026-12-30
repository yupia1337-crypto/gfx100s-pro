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

def apply(root):
    src=root/'payload/src'
    change(src/'gfxp_panel.h',[
        ('static uint32_t wall_rect, wall_tail;', '''static uint32_t wall_rect, wall_tail;
/* Only DOTLCD accesses the pixels under wall_owner. Invalidate on every
 * explicit re-selection. No pointers into scratch survive a closing flush. */
static uint8_t still26[PRO_TOPLCD_FB_BYTES];
static uint32_t saved26, parameter26;
static unsigned held26(unsigned mode) {
    return mode && __atomic_load_n(&saved26,__ATOMIC_ACQUIRE)==mode &&
        __atomic_load_n(&wall_ending,__ATOMIC_ACQUIRE)==mode;
}'''),
        ("    char label[4] = {stage,", """    if (stage!='L' && __atomic_load_n(&parameter26,__ATOMIC_ACQUIRE)) {
        stage='P';
        suffix=held26(mode) ? 'C' : 0;
    }
    char label[4] = {stage,"""),
        ('    __atomic_store_n(&wall_u_tag,0u,','''    __atomic_store_n(&saved26,0u,__ATOMIC_RELEASE);
    __atomic_store_n(&parameter26,0u,__ATOMIC_RELEASE);
    __atomic_store_n(&wall_u_tag,0u,'''),
        ('    wall_base(fb, mode, 0u);','''    if (held26(mode)) {
        for (unsigned i=0;i<PRO_TOPLCD_FB_BYTES;i++) fb[i]=still26[i];
    } else {
        wall_base(fb, mode, 0u);
        if (wall_pin()==mode) {
            for (unsigned i=0;i<PRO_TOPLCD_FB_BYTES;i++) still26[i]=fb[i];
            __atomic_store_n(&saved26,mode,__ATOMIC_RELEASE);
        }
    }'''),
        ('PRO_TLCD_NO_NEON static unsigned wall_frame(void)', '''/* Observe the parameter renderer's own submit separately from the
 * rectangular clear. Keep the arguments, callback, result and single
 * queue operation. The producer must never touch DOTLCD pixels. */
__attribute__((used,retain,noinline)) PRO_TLCD_NO_NEON
uint32_t gfxp_panel_submit26(uint32_t flag, uint32_t cb)
{
    if (wall_pin() || wall_down()) {
        uint32_t pin = wall_pin(), idle = 0u;
        if (!pin && (pin=wall_choice()))
            (void)__atomic_compare_exchange_n(&wall_ending,&idle,pin,0,
                                             __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
        if (pin && wall_pin()==pin) __atomic_store_n(&parameter26,1u,__ATOMIC_RELEASE);
    }
    typedef uint32_t (*queue26)(uint32_t,uint32_t);
    return ((queue26)(uintptr_t)0x0124bef0u)(flag,cb);
}

PRO_TLCD_NO_NEON static unsigned wall_frame(void)'''),
        ('if (!wall_available()) { wall_release(); mode = 3u; }',
         'if (!held26(mode) && !wall_available()) { wall_release(); mode = 3u; }')])
    change(src/'pro_toplcd_hud.c',[
        ('unsigned same = wall_available() &&','unsigned same = (held26(wallpaper) || wall_available()) &&')])
