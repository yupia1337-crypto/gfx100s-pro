#include "gfxp_observe.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * The film card already resolves the highlighted row. A transient cursor
 * must not commit a setting, change banks or start I/O from the paint task.
 */
#if defined(__arm__)
#include "pro_hil_bridge.h"
#include "pro_soft_sleep.h"
static uint32_t gfxp_film_cursor;
extern void gfxp_trial_end(void);

extern unsigned gfxp_trial_prepare(unsigned tag);
/* The cursor is an integer token, never a table address. Its low two
 * bits are the film tag, followed by flags and a UI-owned generation.
 * Re-entering the same film on the same list is still a new trial. */
enum { GP_PENDING = 4u, GP_REVOKED = 8u, GP_NATIVE_B = 16u, GP_NEXT = 32u };
static uint32_t gp_generation, gp_trial_list;
static uint8_t gp_position, gp_source_mode;
#include "pro_time.h"
static struct {
    ProLimit limit;
    unsigned ticket;
    uint8_t profile, ready, base;
} gp_delay;  /* written by the UI task only, per accepted cursor */

static unsigned gp_preview_ready(unsigned cursor) {
    if (!gp_delay.ready) {
        unsigned n = gfxp_trial_ticket();
        unsigned result = gfxp_trial_prepare(cursor & 3u);
        if (!result) return 0u;
        if (gp_delay.profile)
            gp_delay.limit = pro_limit(gp_delay.profile == 1u ? 120u : 300u);
        gp_delay.ticket = n;
        gp_delay.base = GP_IN_USE;
        gp_delay.ready = (uint8_t)result;
    }
    if (gp_delay.ticket != gfxp_trial_ticket() ||
        ((cursor & GP_NATIVE_B) && GP_IN_USE != gp_delay.base)) {
        gfxp_film_clear(0u);
        return 0u;
    }
    return (!gp_delay.profile || pro_limit_over(&gp_delay.limit)) ? gp_delay.ready : 0u;
}

static unsigned gp_shooting_ui(void) {
    unsigned ui = *(const volatile uint8_t *)PRO_SS_FW_UI_MODE_ADDR;
    return (ui == PRO_SS_UI_MODE_REC || ui == PRO_SS_UI_MODE_SETUP_REC) &&
           !*(const volatile uint8_t *)PRO_SS_FW_REASON_KEY_PWR_FLAG_ADDR;
}

void gfxp_trial_note(unsigned cursor, unsigned code) {
    gfxp_preview_emit(12u, (code << 6) | ((cursor & 3u) << 4));
}

static __attribute__((noinline)) unsigned gp_reason(unsigned cursor) {
    /* Each indication can precede the others while the old list is visible. */
    if ((*(const volatile uint32_t *)PRO_HIL_FW_MOVIE_SW_WORD & PRO_HIL_FW_MOVIE_SW_BIT) ||
        FUJI_UI_BLOCK[0] == 44u || movie_active() ||
        *(const volatile uint16_t *)PRO_HIL_FW_LAST_SCR_NO_ADDR == PRO_SS_SCR_MOVIE_REC) return 14u;
    if (CANCEL_EVENT == EV_BACK) return 5u;
    uint32_t list = __atomic_load_n(&gp_trial_list, __ATOMIC_ACQUIRE);
    if (!CANCEL_OPEN || (cursor & GP_REVOKED) || list != CANCEL_LIST || list != s_copy_list) return 4u;
    unsigned held = __atomic_load_n(&gp_prior, __ATOMIC_ACQUIRE);
    if (GP_DIAL != s_before.position || (held && GP_DIAL != gp_position)) return 6u;
    if (cursor & (GP_PENDING | GP_NATIVE_B)) {
        if (!gp_shooting_ui()) return 11u;
        if (gp_source_mode != FUJI_UI_BLOCK[0] || ((held || !(cursor & GP_PENDING)) && GP_IN_USE)) return 15u;
    }
    return __atomic_load_n(&s_copy_valid, __ATOMIC_ACQUIRE) ? 0u : 7u;
}

static __attribute__((noinline)) void gp_refresh_trial(void) {
    ++s_store_depth;
    refresh_live_view();
    --s_store_depth;
}

static __attribute__((noinline)) void gfxp_film_clear(unsigned back) {
    /* Only the owning UI turn can return the working film. A nested or
     * non-UI cancellation still disarms the image path immediately. */
    if (s_store_depth || cancel_task() != UI_TASK) {
        unsigned c = __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE);
        if (c) __atomic_compare_exchange_n(&gfxp_film_cursor, &c, c | GP_REVOKED, 0,
                                            __ATOMIC_RELEASE, __ATOMIC_RELAXED);
        gfxp_trial_end();
        return;
    }
    unsigned cursor = __atomic_exchange_n(&gfxp_film_cursor, 0u, __ATOMIC_ACQ_REL);
    gfxp_trial_end();
    if (!cursor) return;
    unsigned state = __atomic_load_n(&gp_pstate, __ATOMIC_ACQUIRE);
    unsigned why = gp_reason(cursor);
    if (back == 1u && why != 14u) why = 5u;
    if (cursor & GP_PENDING) {
        unsigned code = back == 2u || why == 15u ? 15u :
                        gp_delay.ready ? 20u + gp_delay.profile : 16u;
        gfxp_trial_note(cursor, code);
    } else {
        if (!(state & 288u)) gfxp_trial_note(cursor, 3u);
        gfxp_trial_note(cursor, why ? why : 10u);
    }
    /* The old image claim has already ended. Do not pulse SEPIA
     * between adjacent native rows. Leave a revoked token so that even
     * a rejected store without a new focus returns the loan on this UI
     * turn (gp_scroll_ui). Only a new accepted focus can replace it. */
    if (back == GP_ROLL && !why && (cursor & GP_NATIVE_B) && gp_prior) {
        __atomic_store_n(&gfxp_film_cursor, cursor | GP_REVOKED, __ATOMIC_RELEASE);
        return;
    }
    unsigned prior = __atomic_exchange_n(&gp_prior, 0u, __ATOMIC_ACQ_REL);
    if (why == 14u || why == 6u) return;
    if (prior) {
        if (GP_DIAL != gp_position || FUJI_UI_BLOCK[0] != gp_source_mode || GP_IN_USE) return;
        GP_FILM_USE(prior);
        if (GP_IN_USE != prior) gfxp_trial_note(cursor, 15u);
    }
    /* Phase 4 can already have consumed the trial via ID4. Repaint on
     * BACK after revocation even when neither colour-stage hook ran. */
    if ((prior || !(cursor & GP_PENDING)) && gp_shooting_ui() &&
        (why == 5u || ((why == 4u || why == 7u || (prior && (cursor & GP_PENDING))) &&
                       CANCEL_EVENT != EV_OK && CANCEL_EVENT != EV_RIGHT)) &&
        ((state & 56u) > 32u || gfxp_preview_mode() == 2u))
        gp_refresh_trial();
}

/* Only the current-setting branch can report the stock backing
 * value. Never substitute a cursor row, in particular an explicit STD. */
uint32_t gfxp_film_current_row(uint32_t value) {
    uint32_t film = gp_builtin_film();
    if (!film || value > 1u || value != __atomic_load_n(PRO_FSIM_LAST_BASE_PTR, __ATOMIC_ACQUIRE))
        return value;
    uint32_t list = cancel_list();
    const FujiMenuTable *t = (const FujiMenuTable *)(uintptr_t)list;
    return list && t->menu_type == 3u && is_film_sim_group(t->disp_grp) &&
           !(t->disp_grp == FUJI_DGRP_FILM_SIM && film - PRO_FSIM_VAL_BASE < 2u) ? film : value;
}

/* Only an accepted UI scroll can publish a trial. Neither header branch
 * changes selection or requests a redraw. The token is bound to the original list. */
static uint32_t gp_active_trial(unsigned live) {
    unsigned v = __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE);
    return v && !(live && (v & GP_PENDING)) && !gp_reason(v) &&
           v == __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE) ? v & 3u : 0u;
}

/* Bit 8 in the private trial word flags a missed raw callback. The public
 * selector is composed separately. Never repeatedly log an idle live gate. */
__attribute__((noinline)) void gfxp_preview_hit(unsigned tag, unsigned written) {
    unsigned v = __atomic_load_n(&gp_pstate, __ATOMIC_ACQUIRE);
    unsigned cursor = __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE);
    unsigned current = (v >> 1) & 3u;
    if ((cursor & (GP_PENDING | GP_REVOKED)) || !current || (tag && tag != current)) return;
    unsigned why = (v & 56u) < 24u ? 13u : !cursor ? 12u :
                   (cursor & 3u) != current ? 11u : gp_reason(cursor);
    if (why && (tag || (v & 32u))) return;
    unsigned next = why ? v | 256u : (v & 32u ? v : (v & ~56u) | 32u) | (written << 3);
    if (next == v || !__atomic_compare_exchange_n(&gp_pstate, &v, next, 0,
                                                   __ATOMIC_RELEASE, __ATOMIC_RELAXED)) return;
    if (!tag && !(v & 32u)) {
        if (!(v & 256u)) gfxp_trial_note(current, 1u);
        gfxp_trial_note(current, why ? why : 2u);
    }
    if (!why) gp_trace_phase(next);
}

/* B can only acquire the completed staging table on a regular UI
 * turn. Do not expose the cursor until its working base is verified. */
static __attribute__((noinline)) unsigned gp_normal_film(void) {
    return pro_bank_based && !pro_bank_based() &&
           ((uint32_t (*)(void))0x01196DACu)() == 6u;
}

static __attribute__((noinline)) unsigned gp_std_allowed(unsigned mode) {
    return ((uint32_t (*)(void))0x0210098Cu)() &&
        (*(const volatile uint8_t *)0x01CC0AAAu || !GP_FILM_RULE(mode,FUJI_DGRP_FILM_SIM,0u));
}

static __attribute__((noinline)) unsigned gp_recover_work(unsigned c) {
    unsigned w = gp_reload;
    if ((c & (GP_NATIVE_B | GP_PENDING)) != GP_NATIVE_B ||
        !w || w > 22u || GP_IN_USE != w || FUJI_UI_BLOCK[0] != gp_source_mode ||
        !s_copy_valid || CANCEL_EVENT == EV_OK || CANCEL_EVENT == EV_RIGHT ||
        pro_card_applying() || !gp_normal_film() || !gp_std_allowed(gp_source_mode) ||
        gp_reason(c) != 15u || c != __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE) ||
        GP_IN_USE != w) return 0u;
    gp_reload = 0u;
    ++s_store_depth;
    GP_FILM_USE(0u);
    --s_store_depth;
    return gp_active_trial(1u) != 0u;
}

static PRO_ROOM_CODE void gp_scroll_ui(unsigned stored) {
    unsigned cursor = __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE);
    if (!cursor || s_store_depth || cancel_task() != UI_TASK) return;
    unsigned reason = gp_reason(cursor);
    if (pro_card_due() && pro_card_row(PRO_CARD_LUT) != PRO_CARD_LOADING) reason = 11u;
    if (reason) {
        if (!stored && reason == 15u && gp_recover_work(cursor)) {
            gp_refresh_trial();
            return;
        }
        gfxp_film_clear(0u);
        return;
    }
    if (cursor & GP_PENDING) {
        if (stored || pro_card_applying() || CANCEL_EVENT == EV_OK || CANCEL_EVENT == EV_RIGHT) return;
        unsigned ready = gp_preview_ready(cursor);
        if (!ready) return;
        /* Preparation may span a switch or a change of the active list. */
        if (gp_reason(cursor) || cursor != __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE)) {
            gfxp_film_clear(0u);
            return;
        }
        if (cursor & GP_NATIVE_B) {
            const FujiMenuTable *t = (const FujiMenuTable *)(uintptr_t)s_copy_list;
            /* As in pro_bank_look, use the current mode's actual rule.
             * No assumption that every still-photo mode has code 33. */
            unsigned old = GP_IN_USE, mode = FUJI_UI_BLOCK[0];
            if (t->disp_grp != FUJI_DGRP_FILM_SIM || t->menu_type != 3u ||
                mode != gp_source_mode || mode == 44u || old > 22u ||
                !gp_std_allowed(mode) ||
                gp_reason(cursor) || GP_IN_USE != old)
                goto refused;
            /* A stock highlight (notably SEPIA) can change its colour
             * processing while the working index is still zero. Reassert
             * STD once, after staging, even in that split state. Borrow
             * only a real, nonzero work code. Never borrow a menu index. */
            if (old || gp_native_dirty) {
                if (gp_native_dirty) {
                    unsigned code = ((uint32_t (*)(uint32_t,uint32_t,uint32_t,uint32_t))
                        0x01023538u)(FUJI_DGRP_FILM_SIM,0u,0u,3u);
                    if (code || gp_reason(cursor) || GP_IN_USE != old) goto refused;
                }
                GP_FILM_USE(0u);
                if (GP_IN_USE) goto refused;
                gp_native_dirty = 0u;
                if (old) {
                    gp_position = s_before.position;
                    __atomic_store_n(&gp_prior, (uint8_t)old, __ATOMIC_RELEASE);
                }
            }
        }
        if (gp_reason(cursor)) goto refused;
        if (ready != 1u) gfxp_trial_note(cursor, 17u);
        if (!__atomic_compare_exchange_n(&gfxp_film_cursor, &cursor, cursor & ~GP_PENDING, 0,
                                         __ATOMIC_RELEASE, __ATOMIC_RELAXED)) {
            gfxp_film_clear(0u);
            return;
        }
    } else {
        if (!stored) return;
        if (!gfxp_preview_mode() || pro_card_applying() ||
            (__atomic_load_n(&gp_pstate, __ATOMIC_ACQUIRE) & 32u)) {
            gfxp_trial_note(cursor, 14u);
            return;
        }
        gfxp_trial_note(cursor, 8u);
    }
    gfxp_trial_note(cursor, gp_delay.profile ? 18u + gp_delay.profile : 9u);
    gp_refresh_trial();
    return;
refused:
    gfxp_film_clear(2u);
}

PRO_ROOM_CODE uint32_t gfxp_film_focus(uint32_t value, uint32_t group) {
    if (!group) {
        uint32_t active = gp_active_trial(0u);
        return active ? PRO_FSIM_VAL_BASE + active - 1u : value;
    }
    uint32_t list = cancel_list(), tag = value - PRO_FSIM_VAL_BASE + 1u;
    const FujiMenuTable *t = (const FujiMenuTable *)(uintptr_t)list;
    unsigned v = __atomic_load_n(&gp_pstate, __ATOMIC_ACQUIRE);
    if (tag - 1u >= 3u || !list || t->disp_grp != group || !s_copy_valid ||
        s_copy_list != list || CANCEL_EVENT == EV_BACK || cancel_task() != UI_TASK) {
        __atomic_store_n(&gp_pstate, (v & ~56u) | 16u, __ATOMIC_RELEASE);
        gp_trace_phase((v & ~56u) | 16u);
        gfxp_trial_note(tag, 11u);
        return 0u;
    }
    __atomic_store_n(&gp_pstate, (v & ~56u) | 24u, __ATOMIC_RELEASE);
    gp_trace_phase((v & ~56u) | 24u);
    unsigned choice = gfxp_preview_choice();
    gp_delay.profile = choice > 2u ? choice - 2u : 0u;
    gp_delay.ready = 0u;
    unsigned work = GP_IN_USE;
    if (work) gp_reload = (uint8_t)work;
    if (!gp_prior) gp_source_mode = FUJI_UI_BLOCK[0];
    __atomic_store_n(&gp_trial_list, list, __ATOMIC_RELAXED);
    gp_generation += GP_NEXT;
    unsigned wait = gfxp_preview_mode() == 2u ?
        GP_PENDING | (group == FUJI_DGRP_FILM_SIM ? GP_NATIVE_B : 0u) : 0u;
    __atomic_store_n(&gfxp_film_cursor, gp_generation | tag | wait, __ATOMIC_RELEASE);
    gfxp_bb_note(GFXP_BB_FILTER, 1u, value);
    return value;
}

uint32_t gfxp_film_pick(uint32_t monitor) {
    if (gfx_pro_native_menus_get_val(PRO_MENU_FLOG2_GAMUT)) return 0u;
    uint32_t custom = gfx_pro_native_menus_get_val(PRO_MENU_CUSTOM_3D_LUT);
    unsigned cursor = monitor == 1u ?
        __atomic_load_n(&gfxp_film_cursor, __ATOMIC_ACQUIRE) : 0u;
    unsigned possible = cursor && !(cursor & (GP_PENDING | GP_REVOKED)) && custom != 3u;
    if (custom && !possible) return 0u;
    uint32_t mode = gfx_pro_native_menus_get_film_sim_pro();
    if (possible && mode <= 4u && gfxp_preview_mode() &&
        !gfx_pro_native_menus_get_val(PRO_MENU_COLOUR_PIPELINE)) {
        uint32_t active = gp_active_trial(1u);
        if (active) return active;
    }
    if (custom) return 0u;
    return mode - 1u < 3u ? 0u : mode;
}
#endif
