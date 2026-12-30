"""GFX PRO 0.26.01. Touch shutter only. No new event registration or card access."""
from pathlib import Path
import re

FEATURES = ()
EXTRA_SITES = ()
TARGETS = ("payload/src/gfxp_touch.h", "payload/src/gfxp_touch.inc",
           "payload/src/pro_display_touch_60hz.c", "payload/src/gfxp_native.inc",
           "payload/src/pro_menu_cancel.inc", "payload/src/ui_local.inc",
           "packer/gfxp_page.py")


def once(src, old, new):
    if src.count(old) != 1:
        raise ValueError("Expected one 0.26.00 touch anchor: "+old[:70])
    return src.replace(old, new)


def header(s):
    s = once(s, "uint32_t tick, mode, af, safe, proof;", "uint32_t tick, mode, af, safe, proof, direct;")
    s = once(s, "        if (a.af != 0) return tc_end(s, a.tick, TC_STALE);",
             """        if (a.af != 0 && !a.proof) return tc_end(s, a.tick, TC_STALE);""")
    s = once(s, """        s->proof = 0;
        s->phase = TC_WAIT;""", """        /* The UI can receive TAP after the AF box is already moving.
         * An early LOCK is accepted only with the same observed SEARCH. */
        s->proof = a.proof;
        if (a.direct) { s->phase = TC_READY; return TC_TAP; }
        if (a.proof && a.af == 1u) { s->phase = TC_SEARCH; return TC_SEEK; }
        if (a.proof && a.af == 2u) { s->phase = TC_READY; return TC_MATCH; }
        s->phase = TC_WAIT;""")
    return once(s, "s->proof != a.proof || a.af != 2)",
                "s->proof != a.proof || (!a.direct && a.af != 2))")


# TSK_TOUCHPANEL is the sole publisher. TSK_UI owns all decisions, including the
# discard token. No AF, IO, queue, or key operations in the contact callback.
DOWN = r"""
typedef struct {
    uint32_t seq, id, start, x, y, box, camera, dial, mode, af;
} TcDown;
static TcDown td;
/* One RAM mailbox. The UI observer drains it without waking a writer.
 * This is evidence of DOWN only, never sufficient to release a shutter. */
uint32_t tc_down26;
static unsigned tc_spent, tc_search_seq, tc_search_box;
#define TC_READ(field) __atomic_load_n(&td.field,__ATOMIC_ACQUIRE)
#define TC_WRITE(field,v) __atomic_store_n(&td.field,(v),__ATOMIC_RELEASE)

static unsigned tc_camera(void) {
    return UI16(0x01C97EB8u) | ((uint32_t)UI16(PRO_HIL_FW_LAST_SCR_NO_ADDR)<<16);
}
static unsigned tc_inside(unsigned x, unsigned y) {
    return x-160u < 704u && y-136u < 496u;
}
static void tc_down(void) {
    unsigned phase=UI8(UI_TP+0x32u);
    if (phase!=1u && !UI8(UI_TP+0x3eu)) {
        if ((phase!=2u && phase!=3u) || !TC_READ(id) ||
            (pro_iabs32((int)UI16(UI_TP+0x2eu)-(int)TC_READ(x))<=18 &&
             pro_iabs32((int)UI16(UI_TP+0x30u)-(int)TC_READ(y))<=18)) return;
    }
    unsigned seq=TC_READ(seq);
    TC_WRITE(seq,seq+1u);
    unsigned mode=gfxp_touch_mode(), id=UI32(UI_TP+0x34u);
    unsigned x=UI16(UI_TP+0x2eu), y=UI16(UI_TP+0x30u), now=UI32(UI_TICK);
    unsigned why = phase!=1u || !tc_enabled(mode) ? TD_TOUCH :
                   !tc_inside(x,y) ? TD_EDGE : tc_guard(1);
    if (!why && (now-g_pro_touch_ui_live.quiet<UI_QUIET ||
                 g_pro_touch_next.up || g_pro_touch_next.list)) why=TD_EVENT;
    if (phase==1u && tc_enabled(mode) && id && !UI8(PRO_MENU_OPEN_BYTE_ADDR) &&
        UI8(PRO_HIL_FW_UI_MODE_ADDR)==3u)
        __atomic_store_n(&tc_down26,(mode<<8) | (why ? why : 1u),__ATOMIC_RELEASE);
    if (why) {
        TC_WRITE(id,0);
        TC_WRITE(seq,seq+2u);
        return;
    }
    TC_WRITE(start,now);
    TC_WRITE(x,x); TC_WRITE(y,y);
    TC_WRITE(mode,mode); TC_WRITE(camera,tc_camera());
    TC_WRITE(dial,UI8(0x01CC0AA7u));
    TC_WRITE(af,UI8(PRO_HIL_FW_AF_STATUS_ADDR));
    TC_WRITE(box,tc_box());
    TC_WRITE(id,id==UI32(UI_TP+0x34u)?id:0u);
    TC_WRITE(seq,seq+2u);
}

static unsigned tc_witness(unsigned id, unsigned choice, unsigned x, unsigned y) {
    unsigned seq=TC_READ(seq);
    if (!seq || (seq&1u) || seq==tc_spent || !id || id!=TC_READ(id) ||
        choice!=TC_READ(mode) || UI32(UI_TICK)-TC_READ(start)>=TC_DEADLINE ||
        tc_camera()!=TC_READ(camera) || UI8(0x01CC0AA7u)!=TC_READ(dial) ||
        id!=UI32(UI_TP+0x34u) || !tc_inside(x,y) ||
        pro_iabs32((int)x-(int)TC_READ(x))>18 ||
        pro_iabs32((int)y-(int)TC_READ(y))>18) return 0;
    return TC_READ(seq)==seq ? seq : 0;
}

/* A normal redraw or lift may be the only SEARCH visible before stock's
 * delayed TAP. Never grant a release here, even if a lock is visible. */
static void tc_before_tap(unsigned ev, unsigned id, unsigned choice) {
    unsigned seq=TC_READ(seq);
    if (!seq || (seq&1u) || seq==tc_spent) return;
    if ((ev!=0x8044u && ev!=0x8046u &&
         ((ev!=PRO_EV_TP_GESTURE_PRESS && ev!=PRO_EV_TP_GESTURE_UNTOUCH) || id!=TC_READ(id))) ||
        UI8(PRO_MENU_OPEN_BYTE_ADDR) || g_pro_touch_next.list || g_pro_touch_next.up) {
        tc_spent=seq;
        return;
    }
    if (choice==TC_DIRECT || TC_READ(af)) return;
    unsigned af=UI8(PRO_HIL_FW_AF_STATUS_ADDR), box=tc_box();
    if (tc_search_seq==seq && (box!=tc_search_box || (af!=1u && af!=2u))) tc_spent=seq;
    if (af==1u && box && TC_READ(box) && box!=TC_READ(box) &&
        tc_witness(TC_READ(id),choice,TC_READ(x),TC_READ(y))==seq) {
        tc_search_seq=seq;
        tc_search_box=box;
    }
}

static unsigned tc_ui_safe(void) {
    for (unsigned i=0;i<8;i++) if (tc_keys[i]) return tc_reject(TD_KEY);
    unsigned why=tc_guard(0);
    return why ? tc_reject(why) : 1u;
}
"""


def logic(s):
    s=once(s, "TC_TEST = 1, TC_SHOOT = 2", "TC_TEST = 1, TC_SHOOT = 2, TC_DIRECT = 3")
    s=once(s, "(GFXP_TOUCH_SHOOT && choice == TC_SHOOT)",
           "(GFXP_TOUCH_SHOOT && (choice == TC_SHOOT || choice == TC_DIRECT))")
    start=s.index("static uint32_t tc_ui_safe(void) {")
    end=s.index("static uint32_t tc_safe(void)",start)
    guard=once(s[start:end],"""static uint32_t tc_ui_safe(void) {
    /* pro_shoot_gate.c:""", """static uint32_t tc_guard(unsigned down) {
    /* pro_shoot_gate.c:""")
    guard=once(guard, "    for (unsigned i = 0; i < 8; ++i) if (tc_keys[i]) return tc_reject(TD_KEY);\n", "")
    guard=once(guard,"if (finger != 0u && finger != 3u)", "if (down ? finger!=1u : (finger!=0u && finger!=3u))")
    guard=once(guard,"    return 1;","    return 0;")
    guard=re.sub(r"return tc_reject\((TD_[A-Z]+)\);",r"return \1;",guard)
    s=s[:start]+guard+DOWN+s[end:]
    s=once(s, "a.mode = UI16(0x01C97EB8u) | ((uint32_t)UI16(PRO_HIL_FW_LAST_SCR_NO_ADDR) << 16);",
           "a.mode = tc_camera();")
    s=once(s,"    a.proof = 0;\n    if (!box)", """    a.proof = 0;
    a.direct = tc_choice == TC_DIRECT;
    if (a.direct) {
        /* Only a physical, single-finger still-view contact can arm DIRECT.
         * Bind the final recheck to this contact, even on an ID reuse. */
        if (tap) {
            a.proof=tc_witness(contact,tc_choice,tc_x,tc_y);
            tc_spent=TC_READ(seq);
        } else a.proof=TC_READ(seq);
        if (!a.proof || a.proof!=tc_spent || TC_READ(id)!=contact ||
            TC_READ(seq)!=a.proof || UI32(UI_TICK)-TC_READ(start)>=TC_DEADLINE)
            a.safe=tc_reject(TD_TOUCH);
        if ((a.af!=0u && a.af!=2u) || (TC_READ(af)!=0u && TC_READ(af)!=2u))
            a.safe=tc_reject(TD_FOCUS);
        return a;
    }
    if (!box)""")
    s=once(s,"        if (tc_at_tap(box)) a.safe = tc_reject(TD_SAME);",
           """        unsigned seq=tc_witness(contact,tc_choice,tc_x,tc_y);
        unsigned origin=TC_READ(box);
        if (tc_at_tap(box)) {
            if (seq && !TC_READ(af) && origin && !tc_at_tap(origin) &&
                (a.af==1u || (a.af==2u && tc_search_seq==seq && tc_search_box==box)) &&
                seq==TC_READ(seq)) {
                tc_origin=origin;
                a.proof=tc_moved=box;
            } else a.safe=tc_reject(TD_SAME);
        }
        tc_spent=TC_READ(seq);""")
    s=once(s, "    if (!tap && !tc.phase) {", """    if (!tap && !tc.phase) {
        tc_before_tap(*ev,p[0],choice);""")
    s=once(s, "        area = p[1] - 160u < 704u && p[2] - 136u < 496u;",
           "        area = tc_inside(p[1],p[2]);")
    s=once(s, "if (!quiet || tc.phase != TC_READY || !GFXP_TOUCH_SHOOT || tc_choice != TC_SHOOT)",
           "if (!quiet || tc.phase != TC_READY || !GFXP_TOUCH_SHOOT || tc_choice == TC_TEST)")
    return once(s, """        if (gfxp_touch_mode() != TC_SHOOT) a.safe = 0;
        if (a.af != 2) tc_reject(TD_FOCUS);""",
                """        if (gfxp_touch_mode() != tc_choice || tc_choice==TC_TEST) a.safe = 0;
        if (!a.direct && a.af != 2) tc_reject(TD_FOCUS);""")


def page(s):
    s=once(s,'("SHOT", "AF-S + ONE SHOT")','("SHOT", "AF-S + ONE SHOT"), ("DIRECT", "TAP / DIRECT")')
    # DIAG moved to g_ui25_menu in 0.25.00. Leave its header at +1024
    # and all existing popup addresses unchanged. Reuse a part of its
    # now-vacant old entries/props space for the five touch properties.
    s=once(s,"        props = entries + 8 * (count + 1)", """        if group == 0x80d and count == 4:
            if t != base:
                raise ValueError("Expected touch first")
            # alloc(0x82c,12) still writes its legacy entry sentinel at
            # +1152. Reserve the entire 13-entry array, including the sentinel.
            props = base + 1024 + TABLE.size + 13*8
            cursor = base + 256
            if entries + 5*8 > cursor or props + 5*48 > base + 1736:
                raise ValueError("Touch capacity")
        else:
            props = entries + 8 * (count + 1)""")
    s=once(s,"        cursor = props + (count + 1) * 48","            cursor = props + (count + 1) * 48")
    return once(s,"    return 16\n", """    if touch_shoot:
        if struct.unpack_from("<II",arena,base-arena_base+20)!=(base+32,base+1160):
            raise ValueError("Touch popup placement")
        for n, (brief, label) in enumerate(ROWS[KEYS.index("touch")][1]):
            if struct.unpack_from("<12I",arena,base-arena_base+1160+48*n)!=(0,text(brief),text(label))+(0,)*9:
                raise ValueError("Touch row overwritten")
        if struct.unpack_from("<12I",arena,base-arena_base+1160+4*48)!=(0xffffffff,)*12:
            raise ValueError("Touch properties overwritten")
    return 16
""")


def apply(root: Path):
    paths=[Path(root)/name for name in TARGETS]
    h,c,d,n,menu,zh,pack=[p.read_text("utf8") for p in paths]
    d=once(d, """uint32_t gfx_pro_hook_tp_gate(void) {
#if defined(__arm__)""","""uint32_t gfx_pro_hook_tp_gate(void) {
#if defined(__arm__)
    tc_down();""")
    d=once(d, "    gfxp_touch_receive(ev, sub, p);",
           """    gfxp_touch_receive(ev, sub, p);
    /* Once accepted, a DIRECT tap cannot also request a stock AF move. */
    if (ev && sub && p && *ev==PRO_EV_TP_GESTURE_TAP &&
        tc_choice==TC_DIRECT && tc.phase==TC_READY)
        pro_touch_swallow_event(ev,sub,p);""")
    n=once(n,"k_gp_counts[GP_N] = { 3, 4, 3, 2,","k_gp_counts[GP_N] = { 4, 4, 3, 2,")
    menu=once(menu, "static void cancel_check(void) {\n    level_check(0u);",
              """/* A closing OK can follow a cursor store without another store. */
static unsigned tc_wait_ok;
static void tc_confirm(unsigned cancel) {
    if (!tc_wait_ok || s_store_depth || cancel_task()!=UI_TASK) return;
    tc_wait_ok=0;
    if (!cancel && CANCEL_EVENT==EV_OK && !pro_card_applying() &&
        (!CANCEL_OPEN || CANCEL_LIST==(uintptr_t)g_gfxp_tables ||
         CANCEL_LIST==(uintptr_t)((const FujiMenuTable *)g_gfxp_tables)->parent))
        gp_store(GP_TOUCH,3u);
}
static void cancel_check(void) {
    if (tc_wait_ok && (!CANCEL_OPEN || CANCEL_LIST!=(uintptr_t)g_gfxp_tables))
        tc_confirm(0u);
    level_check(0u);""")
    menu=once(menu, "void gfx_pro_menu_closing(uint32_t back) {",
              "void gfx_pro_menu_closing(uint32_t back) {\n    if (tc_wait_ok) tc_confirm(back);")
    menu=once(menu, "    if (gp_control_row(disp_grp,item_val)) {",
              """    /* A hover, a delayed store or an unrelated popup cannot arm DIRECT. */
    if (tc_wait_ok && !s_store_depth && cancel_task()==UI_TASK) tc_wait_ok=0;
    if (disp_grp==0x80du && item_val==3u) {
        if (!CANCEL_OPEN || CANCEL_LIST!=(uintptr_t)g_gfxp_tables ||
            s_store_depth || cancel_task()!=UI_TASK || pro_card_applying()) return 1u;
        if (CANCEL_EVENT!=EV_OK) {
            tc_wait_ok=CANCEL_EVENT!=EV_BACK && gp_get(GP_TOUCH)!=3u;
            return 1u;
        }
    }
    if (gp_control_row(disp_grp,item_val)) {""")
    zh=once(zh,"    if (off+16u<=sizeof(g_menu_str_pool) && fx &&", """    if (off+7u<=sizeof(g_menu_str_pool) && ui26_starts(s,"DIRECT") && !s[6])
        ui26_wordout(&b,u"直拍");
    else if (off+13u<=sizeof(g_menu_str_pool) && ui26_starts(s,"TAP / DIRECT") && !s[12])
        ui26_wordout(&b,u"单击直拍");
    else if (off+16u<=sizeof(g_menu_str_pool) && fx &&""")
    for p,text in zip(paths,(header(h),logic(c),d,n,menu,zh,page(pack)),strict=True):
        p.write_text(text,encoding="utf8",newline="\n")
