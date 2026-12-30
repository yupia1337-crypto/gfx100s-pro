#include "gfxp_observe.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * Included in the upstream TSK_UI receive path, inside its __arm__ guard. */
#include "gfxp_touch.h"
#include "pro_hil_bridge.h"
#include "pro_sd_ready.h"

extern unsigned gfxp_touch_mode(void);
static TcState tc;
static uint32_t tc_status;
/* Keep the compact on-camera diagnostic separate from the replay word.
 * Only TSK_UI writes tc_detail. It is consumed by the current sample. */
static uint32_t tc_menu, tc_detail;
enum {
    TD_KEY = 12, TD_STILL, TD_AFS, TD_RATIO, TD_LCD, TD_BUSY,
    TD_TOUCH, TD_EDGE, TD_SAME, TD_BOX, TD_EVENT, TD_FOCUS
};
#pragma clang attribute push (__attribute__((minsize)), apply_to=function)
static __attribute__((noinline)) unsigned tc_reject(unsigned code) {
    if (!tc_detail) tc_detail = code;
    return 0;
}
unsigned gfxp_touch_display(void) {
    return __atomic_load_n(&tc_menu, __ATOMIC_ACQUIRE);
}
static uint32_t tc_x, tc_y, tc_origin, tc_moved, tc_keys[8];
static uint8_t tc_dial;
static unsigned tc_choice; /* latched at TAP, never upgrade an observation */
enum { TC_TEST = 1, TC_SHOOT = 2, TC_DIRECT = 3 };

static unsigned tc_enabled(unsigned choice) {
    return choice == TC_TEST || (GFXP_TOUCH_SHOOT && (choice == TC_SHOOT || choice == TC_DIRECT));
}

/* Optional read-only menu feedback. Last result survives entering the menu.
 * Low byte: TC_* result, next: sampled global AF, upper 16: UI event. */
__attribute__((used, retain)) unsigned gfxp_touch_status(void) {
    return __atomic_load_n(&tc_status, __ATOMIC_ACQUIRE);
}
static void tc_publish(unsigned reason, uint32_t af, uint32_t ev) {
    if (reason) {
        unsigned label = (tc_detail && (reason == TC_BLOCKED || reason == TC_CANCEL))
                         ? tc_detail : reason;
        __atomic_store_n(&tc_menu, label, __ATOMIC_RELEASE);
        __atomic_store_n(&tc_status, reason | (af << 8) | (ev << 16), __ATOMIC_RELEASE);
        if (reason <= TC_OBSERVED) gfxp_bb_note(GFXP_BB_FOCUS,2u,reason);
        if (label != reason) gfxp_bb_note(GFXP_BB_FOCUS,3u,label);
        if (reason == TC_SENT) gfxp_bb_note(GFXP_BB_SHUTTER,4u,0u);
    }
    tc_detail = 0;
}

/* pro_subject_look.inc look_box and test_second_look.c: signed offsets,
 * X right, Y up, ~3.5% of image width/step. Accept only a central tap
 * with a NEW box within half a fine step, stable from search to release.
 * Reading the coordinates twice rejects an updating pair. */
static uint32_t tc_box(void) {
    const uint32_t raw = UI16(0x01C97F46u);
    const int x = (int8_t)raw, y = (int8_t)(raw >> 8);
    if (x < -12 || x > 12 || y < -8 || y > 8 || raw != UI16(0x01C97F46u)) return 0;
    return raw + 1;
}

static uint32_t tc_at_tap(uint32_t box) {
    const int x = (int8_t)(box - 1), y = (int8_t)((box - 1) >> 8);
    return box && pro_iabs32((int)tc_x - 512 - x*36) <= 18 &&
                  pro_iabs32((int)tc_y - 384 + y*36) <= 18;
}

static uint32_t tc_guard(unsigned down) {
    /* pro_shoot_gate.c: INPUT drive, UI transition, exposure. AF-S raw 2
     * only (GF50 survey in test_surround_crop.c). pro_native_menus.c: movie.
     * pro_soft_sleep.h: power. pro_osd_abgr_hook.c: panel_settled. */
    if (UI8(PRO_HIL_FW_UI_MODE_ADDR) != 3u || UI8(0x01CBFC9Bu) ||
        UI8(PRO_MENU_OPEN_BYTE_ADDR) || UI8(0x01CC0036u)) return TD_STILL;
    if (UI8(PRO_TP_ENABLE_BYTE_ADDR) != 1u) return TD_TOUCH;
    if (UI8(0x01C97F22u) != 2u) return TD_AFS;
    if (UI8(PRO_HIL_FW_RECCONT_04)) return TD_STILL;
    if (UI8(0x01CC27BCu) || UI8(0x0343EF85u)) return TD_BUSY;
    if (UI8(0x01C97F28u)) return TD_RATIO;
    /* A lift is required only after DOWN. Always reject a second finger. */
    if ((!down && (UI8(UI_TP + 0x2Cu) & 0x80u)) || UI8(UI_TP + 0x3Eu)) return TD_TOUCH;
    if (UI8(0x01C97EB8u) == 44u || (UI32(PRO_HIL_FW_MOVIE_SW_WORD) & PRO_HIL_FW_MOVIE_SW_BIT))
        return TD_STILL;
    const uint32_t finger = UI8(UI_TP + 0x32u);
    if (down ? finger!=1u : (finger!=0u && finger!=3u)) return TD_TOUCH;
    const uint32_t screen = UI16(PRO_HIL_FW_LAST_SCR_NO_ADDR);
    if (screen != PRO_HIL_SCR_REC && screen != PRO_HIL_SCR_REC_ALT) return TD_LCD;
    const uint32_t panel = 0x018A4150u;
    if (UI8(panel + 0x1C) || UI8(panel + 0x36) || UI8(panel + 0x38)) return TD_LCD;
    const uint32_t size = UI32(PRO_LCDC1_MMIO_BASE + PRO_LCDC1_SRC_SIZE_OFF);
    const uint32_t h = (size >> 16) & 0xfffu;
    if ((size & 0xfffu) != 1024 || h != 768) return TD_LCD;
    return 0;
}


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
static uint32_t tc_safe(void) {
    if (!tc_ui_safe()) return 0;
    /* Stock read-only key query from pro_stack_series.c and card checks
     * from pro_sd_ready.h. No timer, wait, file I/O or card ownership. */
    uint32_t (*held)(uint32_t) = (uint32_t (*)(uint32_t))0x01158E40u;
    if (held(SG_S1) || held(SG_S2)) return tc_reject(TD_KEY);
    if (__atomic_load_n(&g_pro_card_taken, __ATOMIC_ACQUIRE) || !pro_card_free())
        return tc_reject(TD_BUSY);
    if (tc.phase == TC_READY) {
        /* The idle query can race a physical press, an exposure or a
         * file claim. Check S1 last. No queue or file calls from here to S2. */
        if (held(SG_S2) || held(SG_S1)) return tc_reject(TD_KEY);
        if (__atomic_load_n(&g_pro_card_taken, __ATOMIC_ACQUIRE) ||
            __atomic_load_n(&g_pro_card_stuck, __ATOMIC_ACQUIRE))
            return tc_reject(TD_BUSY);
        return tc_ui_safe();
    }
    return 1;
}

static TcSample tc_sample(uint32_t contact, unsigned tap) {
    TcSample a;
    tc_detail = 0;
    a.safe = tc_enabled(tc_choice) && gfxp_touch_mode() == tc_choice &&
             !g_pro_touch_next.up && !g_pro_touch_next.list;
    if (a.safe && (!contact || contact != UI32(UI_TP + 0x34u))) a.safe = tc_reject(TD_TOUCH);
    if (a.safe) a.safe = tc_safe();
    a.mode = tc_camera();
    /* Same physical dial position as pro_card_load.c:where() and
     * pro_menu_cancel.inc:cancel_read(). A C-bank change need not change a.mode. */
    const uint8_t dial = UI8(0x01CC0AA7u);
    if (tap) tc_dial = dial;
    else if (dial != tc_dial) a.safe = tc_reject(TD_STILL);
    a.tick = UI32(UI_TICK);
    a.af = UI8(PRO_HIL_FW_AF_STATUS_ADDR);
    const uint32_t box = tc_box();
    a.proof = 0;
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
    if (!box) a.safe = tc_reject(TD_BOX);
    else if (contact != UI32(UI_TP + 0x34u)) a.safe = tc_reject(TD_TOUCH);
    if (tap) {
        tc_origin = box;
        tc_moved = 0;
        unsigned seq=tc_witness(contact,tc_choice,tc_x,tc_y);
        unsigned origin=TC_READ(box);
        if (tc_at_tap(box)) {
            if (seq && !TC_READ(af) && origin && !tc_at_tap(origin) &&
                (a.af==1u || (a.af==2u && tc_search_seq==seq && tc_search_box==box)) &&
                seq==TC_READ(seq)) {
                tc_origin=origin;
                a.proof=tc_moved=box;
            } else a.safe=tc_reject(TD_SAME);
        }
        tc_spent=TC_READ(seq);
    } else if (box != tc_origin || tc_moved) {
        if (!tc_at_tap(box) || (tc_moved && box != tc_moved)) a.safe = tc_reject(TD_BOX);
        else a.proof = tc_moved = box;
    }
    return a;
}

static void tc_observe(uint32_t ev, uint32_t contact, unsigned tap, unsigned area) {
    TcSample a = tc_sample(contact, tap);
    if (!area) a.safe = tc_reject(tap ? TD_EDGE : TD_EVENT);
    if (!tap && ev && ev != 0x8044u && ev != 0x8046u) tc_reject(TD_EVENT);
    if (!tap && tc.phase == TC_SEARCH && (a.af != 1 && a.af != 2)) tc_reject(TD_FOCUS);
    if (!tap && tc.phase == TC_SEARCH && a.proof != tc.proof &&
        (tc.proof || a.af != 1u)) tc_reject(TD_BOX);
    unsigned result = tc_receive(&tc, a, ev ? ev : 0x8044u, contact);
    if ((!GFXP_TOUCH_SHOOT || tc_choice != TC_SHOOT) && result == TC_MATCH)
        result = tc_end(&tc, a.tick, TC_OBSERVED);
    tc_publish(result, a.af, ev);
}

static void gfxp_touch_receive(const uint32_t *ev, const uint32_t *sub, const uint32_t *p) {
    if (tc.phase == TC_RELEASE) return;
    if (!ev || !sub || !p) {
        if (tc.phase) tc_publish(tc_end(&tc, UI32(UI_TICK), TC_CANCEL), 0, 0);
        return;
    }
    /* The receive path still carries the 0x800 key-up bit. Treat every
     * observed held key (including unknown ones) as competing input. */
    if (tc_key_edge(*ev, *sub)) {
        const unsigned id = *ev & 255u, mask = 1u << (id & 31);
        if (*ev & SG_REL) tc_keys[id >> 5] &= ~mask;
        else tc_keys[id >> 5] |= mask;
    }
    const unsigned choice = gfxp_touch_mode();
    if (!tc_enabled(choice) || (tc.phase && tc_choice != choice)) {
        if (tc.phase) tc_publish(tc_end(&tc, UI32(UI_TICK), TC_CANCEL), 0, 0);
        return;
    }
    const uint32_t tap = *ev == PRO_EV_TP_GESTURE_TAP;
    if (!tap && !tc.phase) {
        tc_before_tap(*ev,p[0],choice);
        /* T24: live-view gesture before the first TAP. Display only;
         * never start tracking, replace an earlier result or post keys. */
        if (*ev - PRO_EV_TP_GESTURE_UNTOUCH <= PRO_EV_TP_GESTURE_PINCH_END - PRO_EV_TP_GESTURE_UNTOUCH &&
            UI8(PRO_HIL_FW_UI_MODE_ADDR) == 3u && !UI8(PRO_MENU_OPEN_BYTE_ADDR) && !gfxp_touch_display())
            __atomic_store_n(&tc_menu, 24u, __ATOMIC_RELEASE);
        return;
    }
    unsigned area = *ev != 0;
    if (tap) {
        if (!tc.phase && UI8(PRO_MENU_OPEN_BYTE_ADDR)) {
            if (p[0] && p[0] != tc.contact) tc.rejected = p[0];
            (void)tc_end(&tc, UI32(UI_TICK), TC_BLOCKED);
            return;
        }
        if (!tc.phase) tc_choice = choice;
        area = tc_inside(p[1],p[2]);
        tc_x = area ? p[1] : 0;
        tc_y = area ? p[2] : 0;
    }
    tc_observe(*ev, tap ? p[0] : tc.contact, tap, area);
}

/* Stock queue takes priority. Reuse the upstream bounded wait and original
 * return convention. A timeout is a chance to sample, never a focus result. */
static unsigned gfxp_touch_next(uint32_t *ev, uint32_t *sub, uint32_t *payload) {
    if (!tc.phase) return 0;
    if (!ev || !sub || !payload) {
        if (tc.phase != TC_RELEASE) tc_publish(tc_end(&tc, UI32(UI_TICK), TC_CANCEL), 0, 0);
        return 0;
    }
    if (tc.phase != TC_RELEASE) {
        unsigned quiet = 0;
        for (unsigned i = 0; tc.phase && i < TC_DEADLINE; ++i) {
            if (g_pro_touch_next.up || g_pro_touch_next.list || gfxp_touch_mode() != tc_choice) break;
            const uint32_t before = UI32(UI_TICK);
            const int r = pro_touch_wait(ev, sub, payload, 10);
            if (!r) {
                /* A real event always wins over a pending press. */
                if (tc.phase == TC_READY) {
                    tc_reject(TD_EVENT);
                    tc_publish(tc_end(&tc, UI32(UI_TICK), TC_CANCEL), 0, *ev);
                }
                return 2u;
            }
            if (r != -50) break;
            if (tc.phase != TC_READY) {
                tc_observe(0, tc.contact, 0, 1);
                /* A lock first seen at the end of a timed receive has
                 * not yet had a chance to lose to a pending stock key. */
                continue;
            }
            const uint32_t now = UI32(UI_TICK);
            if (now == before || now - tc.start >= TC_DEADLINE) {
                tc_publish(tc_end(&tc, now, TC_TIMEOUT), UI8(PRO_HIL_FW_AF_STATUS_ADDR), 0);
                return 0;
            }
            quiet = 1;
            break;
        }
        if (!tc.phase) return 0;
        if (!quiet || tc.phase != TC_READY || !GFXP_TOUCH_SHOOT || tc_choice == TC_TEST) {
            tc_publish(tc_end(&tc, UI32(UI_TICK), TC_CANCEL), 0, 0);
            return 0;
        }
    }
    if (!GFXP_TOUCH_SHOOT) return 0;
    TcSample a = { .tick = UI32(UI_TICK) };
    if (tc.phase != TC_RELEASE) {
        a = tc_sample(tc.contact, 0);
        if (gfxp_touch_mode() != tc_choice || tc_choice==TC_TEST) a.safe = 0;
        if (!a.direct && a.af != 2) tc_reject(TD_FOCUS);
    }
    const unsigned key = tc_key(&tc, a);
    if (!key) {
        tc_publish(TC_CANCEL, a.af, 0);
        return 0;
    }
    /* Same TSK_UI event format and immediate key-up as upstream menu keys.
     * Key-up takes priority over all state changes, including disabling. */
    pro_touch_swallow_event(ev, sub, payload);
    /* The empty-event helper clears six words. A real key uses the same
     * twelve-word buffer copied by pro_touch_wait. Never forward old data. */
    for (unsigned i = 6; i < 12; ++i) payload[i] = 0;
    *ev = key;
    if (key == SG_S2) tc_publish(TC_SENT, a.af, key);
    return 1;
}
#pragma clang attribute pop
