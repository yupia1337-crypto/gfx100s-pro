"""Overlay the released 0.26.02 photo menus. Do not change the movie pipeline."""
from resident import require, VERSION

# 16 entries (including the terminator) live after the bilingual dictionary.
# No existing control, FX status pointer or copy/cancel address moves.
SLOTS = (
    ('RIDGE 07', '山景 07'), ('RIDGE 08', '山景 08'), ('RIDGE 09', '山景 09'),
    ('RIDGE 10', '山景 10'), ('RIDGE 11', '山景 11'), ('RIDGE 12', '山景 12'),
    ('RIDGE 13', '山景 13'), ('RIDGE 14', '山景 14'), ('RIDGE 15', '山景 15'),
)
GALLERY = tuple((f'{n:02}', f'{n:02} {en}', f'{n:02} {zh}') for n,(en,zh) in enumerate(SLOTS,7))
GUIDE = {'OG 4:3 GUIDE':'OG 4:3 指引', 'INFO':'说明', 'MOVIE > MODE':'录像 > 摄像模式',
         'COL 1 ROW 5/6':'第一列 第5或6行'}
NEW = {**GUIDE, **{en:zh for _,en,zh in GALLERY}}

def change(file,*pairs):
    s=file.read_text('utf8')
    for old,new in pairs:
        require(s.count(old)==1, file.name+' missing or ambiguous '+old[:54])
        s=s.replace(old,new)
    file.write_text(s,'utf8',newline='\n')

def apply(root):
    s=root/'payload/src'
    change(root/'packer/gfxp_page.py',
           ("('06', 'WALLPAPER 06')", "('06', 'WALLPAPER 06'), "+', '.join(repr((i,e)) for i,e,_ in GALLERY)),
           ('("MOVIE GUIDE", (("4K", "MOVIE MODE > 4K"), ("OG", "MOVIE MODE > OG")))',
            '("OG 4:3 GUIDE", (("INFO", "MOVIE > MODE"), ("INFO", "COL 1 ROW 5/6")))'),
           ("'MOVIE GUIDE': '录像指引', ", ""),
           ("'MOVIE MODE > 4K': '摄像模式 > 4K', 'MOVIE MODE > OG': '摄像模式 > OG'",repr(NEW)[1:-1]),
           ('!= 3000 or ui < arena_base or ui+3000','!= 4280 or ui < arena_base or ui+4280'),
           ('if len(data)>1024:', 'if len(data)>1216:'),
           ('        child, ce, cp = alloc(2096+k, len(options), 1389+k)', '''        # Keep the original 6-row physical reserve before the motion list.
        child, ce, cp = alloc(2096+k, 6 if k==0 else len(options), 1389+k)
        if k==0:
            if len(options)!=15 or child!=base+3336:
                raise ValueError("Unexpected gallery offset")
            ce,cp=ui+3384,ui+3384+16*8
            write_arena(child+20,struct.pack("<II",ce,cp))
            write_entry(ce+15*8,SENTINEL,0)
            write_props(cp+15*48,[0xFFFFFFFF]*12)'''))
    change(s/'pro_native_menus.c',
           ('The remaining 2048 are relative string offsets and bounded UTF-16.',
            'Then 2432 bytes of translations and 896 bytes of gallery choices.'),
           ('g_ui25_menu[1500]', 'g_ui25_menu[2140]'),
           ('at > 1022u','at > 1214u'),('> 1022u - at','> 1214u - at'))
    change(s/'gfxp_native.inc',
           ('4, 4, 3, 2, 6, 6, 5, 5, 4, 4, 5','4, 4, 3, 2, 15, 6, 5, 5, 4, 4, 5'),
           ("    dst[53] = (char)('1' + gp_get(GP_LIB));", """    unsigned number=gp_get(GP_LIB)+1u;
    dst[52]=(char)('0'+number/10u);
    dst[53]=(char)('0'+number%10u);"""))
    change(s/'gfxp_panel.h', ('slot >= 6u || slot != gfxp_lab_get(0u)','slot >= 15u || slot != gfxp_lab_get(0u)'))
    change(s/'pro_card_load.c',
           ("        s_path[7]='0'; s_path[8]=(char)('1'+slot);","""        if (slot>=15u) return 4u;
        s_path[7]=(char)('0'+(slot+1u)/10u);
        s_path[8]=(char)('0'+(slot+1u)%10u);"""))
    change(s/'pro_menu_cancel.inc',
           ('        uint32_t code=1u+gp_get(GP_PANEL)+3u*gp_get(GP_LIB)+18u*gp_get(GP_MOTION);',
            '''        /* Keep all original codes 1..108. Extend with a second bank. */
        unsigned slot=gp_get(GP_LIB), motion=gp_get(GP_MOTION);
        uint32_t code=1u+gp_get(GP_PANEL)+(slot<6u ? 3u*slot+18u*motion :
            108u+3u*(slot-6u)+27u*motion);'''),
           ('    if (CANCEL_OPEN) return 0u;\n    if (__atomic_compare_exchange_n(&gfxp_wall_pref',
            '    if (code-1u>=270u || CANCEL_OPEN) return 0u;\n    if (__atomic_compare_exchange_n(&gfxp_wall_pref'),
           ('        unsigned val=code-1u, mode=val%3u;', '''        unsigned ext=code>108u;
        unsigned val=code-1u-(ext?108u:0u), mode=val%3u;'''),
           ('s_gfxp_values+GP_LIB,(val/3u)%6u,','s_gfxp_values+GP_LIB,ext ? 6u+(val/3u)%9u : (val/3u)%6u,'),
           ('s_gfxp_values+GP_MOTION,val/18u,','s_gfxp_values+GP_MOTION,ext ? val/27u : val/18u,'),
           ('    uint32_t handled = menu_store(disp_grp, item_val);', '''    uint32_t handled = menu_store(disp_grp, item_val);
    /* A forwarded pixel request only. Never issue a second camera store. */
    if (!handled && disp_grp==FUJI_DGRP_MOVIE_PIXEL && item_val<6u && ui &&
        s_store_depth==1u && !pro_card_applying() && CANCEL_OPEN && CANCEL_EVENT!=EV_BACK)
        gfxp_bb_note(GFXP_BB_VIDEO,16u,item_val);'''))
    change(s/'gfxp_blackbox.h',('#define GFXP_BB_VERSION "0.26.02"',f'#define GFXP_BB_VERSION "{VERSION}"'))
    change(s/'gfxp_blackbox_writer.inc',
           ('case 0x830u: case 0x831u: return value<6u;', 'case 0x830u: return value<15u;\n    case 0x831u: return value<6u;'),
           ('kind==GFXP_BB_VIDEO && e->a-12u<4u','kind==GFXP_BB_VIDEO && e->a-12u<5u'),
           ('static uint32_t bb_known(uint32_t k,uint32_t a,uint32_t b) {',
            'static uint32_t bb_known(uint32_t k,uint32_t a,uint32_t b,uint32_t modern) {'),
           ('if (a==9u || a==10u) return b-1u<108u;', 'if (a==9u || a==10u) return b-1u<(modern?270u:108u);\n        if (!modern && (b>>8)==0x830u && (b&255u)>=6u) return 0u;'),
           ('case GFXP_BB_VIDEO: return bb_video_value(a,b);', 'case GFXP_BB_VIDEO: return a==16u ? modern && b<=5u : bb_video_value(a,b);'),
           ('if (a==10u) return b-1u<108u;', 'if (a==10u) return b-1u<(modern?270u:108u);'),
           ('if (a==7u) return (b>>2)<6u', 'if (a==7u) return (b>>2)<(modern?15u:6u)'),
           ('''    if (bb_text(&probe,end,"0.26.01," BB_ORIGIN ",")) prefix="0.26.01," BB_ORIGIN ",";''',
            '''    uint32_t modern=bb_text(&probe,end,BB_PREFIX);
    if (!modern) {
        probe=p;
        if (bb_text(&probe,end,"0.26.02," BB_ORIGIN ",")) prefix="0.26.02," BB_ORIGIN ",";
        else prefix="0.26.01," BB_ORIGIN ",";
    }'''),
           ('!bb_known(k,a,b)', '!bb_known(k,a,b,modern)'))

def captions(image):
    """Replace four localized caption strings only, leaving the icons and tables alone."""
    for addr,bits,zh in [(0x40039e0,10,1),(0x4003a04,12,1),(0x4003a28,10,0),(0x4003a48,12,0)]:
        before=('3840 x 2880 '+('片门' if zh else '')+str(bits)+'b\0').encode('utf-16-le')
        after=('OG 4:3 '+str(bits)+'b\0').encode('utf-16-le')
        require(len(after)<=len(before) and image[addr:addr+len(before)]==before,'OG label drift')
        image[addr:addr+len(before)]=after.ljust(len(before),b'\0')

