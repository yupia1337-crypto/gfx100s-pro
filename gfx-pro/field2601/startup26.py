"""Boot observations and on-demand card work on the owner’s 0.26.00 tree."""
from resident import layout
change = layout.change
from pathlib import Path
import csv

PREVIOUS=Path(__file__).resolve().parent.parent/'history/sd-E-02600-20261230-161931/previous/GFXLOG/BB001341.CSV'

def prior(path):
    # Transfer only the display selection, never invent a log session.
    with path.open('r',encoding='ascii',newline='') as stream:
        pages=list(csv.DictReader(stream))
    keys=('version','origin','session','block','count')
    if len(pages)!=9 or any(tuple(q[k] for k in keys)!=('0.09.00','CAMERA','1203','1341','8') for q in pages):
        raise ValueError('unexpected previous journal')
    if ([int(q['seq']) for q in pages]!=[*range(872,880),879]
        or (pages[-1]['kind'],pages[-1]['a'],pages[-1]['b'])!=('16','0','0')
        or pages[-1]['tick10']!=pages[-2]['tick10']
        or (pages[0]['kind'],pages[0]['a'],pages[0]['b'])!=('5','9','2')):
        raise ValueError('no verified WALL01 preference')
    return int(pages[0]['b'])

def apply(root):
    src=root/'payload/src'
    change(src/'gfxp_diag.inc',[
        ('mode-1u<2u) return 24u+mode','mode-1u<3u) return 24u+mode'),
        ('TEST (T25) or SHOT (T26)','TEST (T25), SHOT (T26) or DIRECT (T27)')])
    # Leave old files in place. Only a proven empty new sequence may inherit WALL01.
    # The menu's compare/exchange still wins if it changes before the scan ends.
    change(src/'gfxp_blackbox_writer.inc',[
        ('BB_CAP = 64, BB_BATCH','BB_CAP = 160, BB_BATCH'),
        ('        BB.prior=GFXP_BB_PRIOR_NONE;\n        bb_next_block();',
         '        BB.prior=GFXP_BB_PRIOR_NONE;\n'
         '#if defined(__arm__) && !defined(PRO_CARD_SIM)\n'
         '        if (!BB_GET(gfxp_wall_pref)) wall_resume_code='+str(prior(PREVIOUS))+'u;\n'
         '#endif\n        bb_next_block();')])
    change(src/'gfxp_observe.c',[
        ('group==0x80eu?4u:group==0x81fu?2u:3u',
         '(group==0x80du || group==0x80eu)?4u:group==0x81fu?2u:3u'),
        ('    if (menu==1u || mode!=3u) return;', '''    if (menu==1u || mode!=3u) return;
    extern uint32_t tc_down26;
    if (LOAD(&tc_down26)) {
        U why=__atomic_exchange_n(&tc_down26,0u,__ATOMIC_ACQ_REL);
        if (why) submit(now,GFXP_BB_DOWN,why>>8,why&255u);
    }'''),
        ('PRO_ROOM_CODE void gfxp_bb_ref(U seq,U tick) {','''/* One event per observed milestone. The clock is the camera tick, not
 * the time of power-on. No wake or I/O, including during a half press. */
static U first_seen26;
__attribute__((used,retain,noinline)) void gfxp_boot26(U phase) {
    if (!phase || phase>6u) return;
    U bit=1u<<phase;
    if (LOAD(&first_seen26)&bit) return;
    if (!(__atomic_fetch_or(&first_seen26,bit,__ATOMIC_RELAXED)&bit))
        submit(pro_steps(),GFXP_BB_STORAGE,26u,phase);
}
PRO_ROOM_CODE void gfxp_bb_ref(U seq,U tick) {'''),
        ('    U prior=LOAD(obs.last+SCREEN);','''    if (s==3u) gfxp_boot26(2u);
    if (s==1u) gfxp_boot26(3u);
    U prior=LOAD(obs.last+SCREEN);''')])
    change(src/'pro_card_load.c',[
        ('static uint32_t wall_pending(void)','''extern void gfxp_boot26(uint32_t);
/* Date is independent of the wallpaper. OFF never preloads the 8748-byte
 * library. At any later menu change the original wake path remains active. */
static unsigned want_wall26(void) {
    return gfxp_panel_mode() && (!wall_done || wall_index != gfxp_lab_get(0u));
}
static uint32_t wall_pending(void)'''),
        ('return !wall_done || wall_index != gfxp_lab_get(0u) ||\n           (!wall_cfg && (gfxp_lab_get(2u)>=3u || gfxp_lab_get(3u)));',
         '''return want_wall26() || (!wall_cfg &&
           ((gfxp_panel_mode() && gfxp_lab_get(2u)>=3u) || gfxp_lab_get(3u)));'''),
        ('    if (wall_index != slot) {','    if (want_wall26() && wall_index != slot) {'),
        ('    if (!wall_start) { wall_start = ms()|1u; return; }','''    unsigned config = !want_wall26();
    if (!wall_start) { wall_start = ms()|1u; return; }'''),
        ('age < (slot || wall_done ?','age < (slot || config ?'),
        ('    if (wall_done) {\n        static const char cfg[]', '    if (config) {\n        static const char cfg[]'),
        ('    } else result = wall_read(slot);','''    } else {
        gfxp_boot26(4u);
        result = wall_read(slot);
        gfxp_boot26(5u);
    }'''),
        ('    if (wall_done) {\n        if (result==6u', '    if (config) {\n        if (result==6u'),
        ('    dx_hit(DX_WORKER);','''    dx_hit(DX_WORKER);
#if defined(__arm__) && !defined(PRO_CARD_SIM)
    gfxp_boot26(1u);
#endif''')])
    change(src/'pro_toplcd_hud.c',[
        ('        g_dotlcd_marked = 1u;','''        extern void gfxp_boot26(uint32_t);
        g_dotlcd_marked = 1u;
        if (!closing) gfxp_boot26(6u);''')])
