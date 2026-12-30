#include "gfxp_observe.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * BACK in a list brings back the choice that was set when the list was opened, as in the stock lists.
 * Stock only takes its own values back, and our store hook gets no call for BACK.
 *
 * The first choice stored in a list keeps a copy of everything our lists can change. The first question
 * asked from another list tells how this one was left. BACK, and nothing else changed since: restore.
 * Any other way out, or any doubt: drop the copy, and the choice stays.
 *
 * Lists on an Fn key (type 3) close the menu before we are asked anything. Our hook is on the call with which
 * stock itself takes its settings back while such a list is still open.
 *
 * DRIVE on its button closes the menu too, and is handled the same way.
 *
 * The value lists of the Q menu (type 2) have code of their own in stock, for BACK. Our hook is on that call.
 *
 * BACK does NOT cancel here, and a choice of ours stays: SOFT SLEEP, and FILM SIMULATION, where stock's own films stay too.
 * A film list has a copy all the same, for USER .CUBE without its file. */
#if defined(__arm__)
#define CANCEL_LIST  (*(const volatile uint32_t *)0x01B07E7Cu)
#define CANCEL_OPEN  (*(const volatile uint8_t *)0x01B08A24u)
#define CANCEL_EVENT (*(const volatile uint32_t *)0x01CB6B70u)
enum { EV_OK = 1u, EV_BACK = 9u, EV_RIGHT = 0x3Cu, UI_TASK = 1u };

typedef struct {
    uint8_t state[sizeof(ProNativeMenuState) - offsetof(ProNativeMenuState, values)];
    uint8_t movie[4];
    uint8_t rate, rate_play;                /* s_rate_chosen, s_rate_play. The rates themselves are stock's to bring back */
    uint8_t gp[GP_N];
    uint8_t af[AFOPT_COUNT];
    int8_t lens[10];
    uint8_t bank[PRO_BANK_COPY];            /* films of C1 to C6 */
    uint8_t position;                       /* mode dial. Turned meanwhile: nothing is brought back */
    uint8_t base;                           /* stock film under ours, 0 or 1 */
    uint8_t mf_mode, mf_option;
    uint8_t drive[DRIVE_MODES];             /* the values the Drive modes start with */
#ifdef PRO_SAVED_SERIES
    uint8_t ser_mode, ser_option;
#endif
} MenuCopy;
static MenuCopy s_before, s_after;
static uint32_t s_copy_list, s_copy_fn, s_copy_valid, s_store_depth;

#define CP_MODE(m) (offsetof(ProNativeMenuState, m) - offsetof(ProNativeMenuState, values))

/* 0 in an interrupt. */
static __attribute__((noinline)) uint32_t cancel_task(void) { return ((uint32_t (*)(void))0x00057E58u)(); }

static void cancel_read(MenuCopy *c) {
    for (uint32_t i = 0; i < sizeof c->state; ++i) c->state[i] = __atomic_load_n(&g_pro_menu_state.values[0] + i, __ATOMIC_RELAXED);
    for (uint32_t i = 0; i < 4u; ++i) c->movie[i] = PRO_VID_BR_MODE_PTR[i];
    c->rate = s_rate_chosen;
    c->rate_play = s_rate_play;
    for (uint32_t i = 0; i < AFOPT_COUNT; ++i) c->af[i] = (uint8_t)pro_af_option(i);
    for (unsigned i = 0; i < GP_N; ++i) c->gp[i] = (uint8_t)gp_get(i);
    pro_lens_values(c->lens, 0u);
    if (pro_bank_copy) pro_bank_copy(c->bank, 0u);
    else for (uint32_t i = 0; i < PRO_BANK_COPY; ++i) c->bank[i] = 0u;
    c->position = *(const volatile uint8_t *)0x01CC0AA7u;
    c->base = *PRO_FSIM_LAST_BASE_PTR;
    for (uint32_t i = 0; i < DRIVE_MODES; ++i) c->drive[i] = s_drive_last[i];
    c->mf_mode = (uint8_t)pro_mf_mode();
    c->mf_option = (uint8_t)pro_mf_option(c->mf_mode);
#ifdef PRO_SAVED_SERIES
    c->ser_mode = (uint8_t)pro_ser_mode();
    c->ser_option = (uint8_t)pro_ser_option(c->ser_mode);
#endif
}

static uint32_t cancel_same(const MenuCopy *a, const MenuCopy *b) {
    const uint8_t *p = (const uint8_t *)a, *q = (const uint8_t *)b;
    for (uint32_t i = 0; i < sizeof *a; ++i) if (p[i] != q[i]) return 0u;
    return 1u;
}

/* The open list if it is one of those above, else 0. */
static uint32_t cancel_list(void) {
    uint32_t list = CANCEL_LIST;
    if (!CANCEL_OPEN || (list & 3u) || !(((list >= 0x00FC0000u && list < 0x00FE0000u) || (list >= 0x0089A000u && list < 0x0089F000u)) ||
                                         (list >= 0x01000000u && list < 0x04000000u))) return 0u;
    const FujiMenuTable *t = (const FujiMenuTable *)(uintptr_t)list;
    if (t->disp_grp == GP_AF_INFO || gp_index(t->disp_grp) < GP_N) return list;
    if (pro_af_group(t->disp_grp)) return list;
    /* DRIVE: the open list is the bar of the mode under the cursor. All of them count as one list, the one above them. */
    if (drive_of_group(t->disp_grp) || is_stock_drive_child_dgrp(t->disp_grp) || t->disp_grp == FUJI_DGRP_DRV_PIXEL_SHIFT)
        return (uint32_t)(uintptr_t)t->parent;
    if (t->disp_grp == FUJI_DGRP_DRV_MENU) return list;         /* that one itself, on the way from bar to bar */
    if (fold_of_group(t->disp_grp)) return list;
    if (is_pro_dgrp(t->disp_grp)) {
#ifdef PRO_USB_DIAGNOSTICS
        if (t->disp_grp == PRO_DGRP_BASE + PRO_MENU_USB_DIAG) return 0u;
#endif
        return t->disp_grp == PRO_DGRP_BASE + PRO_MENU_SOFT_SLEEP ? 0u : list;
    }
    switch (t->disp_grp) {
        case FUJI_DGRP_DRANGE: case FUJI_DGRP_DRP: case FUJI_DGRP_SMOOTH_SKIN: case FUJI_DGRP_RAW_REC:
        case FUJI_DGRP_MOVIE_PIXEL: case FUJI_DGRP_MOVIE_FPS: case FUJI_DGRP_MOVIE_BITRATE:
        case FUJI_DGRP_FACE_EYE: case FUJI_DGRP_MOV_FACE_EYE: case FUJI_DGRP_EYE_PRIO: case FUJI_DGRP_MOV_EYE_PRIO:
        case FUJI_DGRP_MF_ASSIST: case FUJI_DGRP_MOV_MF_ASSIST:
        case FUJI_DGRP_FILM_SIM: case FUJI_DGRP_MOV_FILM_SIM: return list;
        default: return 0u;
    }
}

extern unsigned gfxp_diag_look(unsigned key);
extern unsigned gfxp_diag_pending(void);
extern unsigned gfxp_diag_capture(void);
extern void gfxp_diag_recording(volatile char *dst);

/* Four characters are reserved for the selection and the last publication.
 * A new request can still be pending while another table is in use. */
static void gp_panel_looks(volatile char *dst, unsigned v, unsigned p) {
    /* Fixed-width guide and NUL immediately before the 13-byte DIAG title. */
    const volatile char *map = dst - (59u*12u+1u+13u);
    const volatile char *sel = map + 12u * (v < PRO_NAMED_LIMIT ? v : 52u);
    const volatile char *pub = map + 12u * (p < 59u ? p : 52u);
    for (unsigned i = 0; i < 4u; ++i) {
        dst[i] = dst[8u+i] = (char)sel[i];
        dst[19u+i] = (char)pub[4u+i];
    }
    dst[5] = (char)pub[8];
    dst[6] = (char)pub[11];
    for (unsigned i = 0; i < 3u; ++i) dst[15u+i] = (char)pub[8u+i];
    for (unsigned i = 0; i < 2u; ++i) {
        unsigned mode = gfxp_diag_look(2u+i);
        char value = mode <= 6u ? (char)('0' + mode) : '-';
        dst[25u + 2u*i] = value;
        dst[33u + 3u*i] = value;
    }
}


/* Only the UI owns the two choices. ISP callbacks update trial
 * evidence only. Neither a racing stage write nor a BACK restores a mode
 * from an old trial. Keep the external status word compatible. */
static unsigned gp_pstate;
static uint8_t gp_mode = 2u, gp_preview_mix = 2u;
static uint8_t s_panel_open, gp_waiting;   /* pending choice + 1, or zero */
__attribute__((used,noinline)) unsigned gfxp_preview_choice(void) {
    return __atomic_load_n(&gp_mode, __ATOMIC_ACQUIRE);
}
__attribute__((used,noinline)) unsigned gfxp_preview_mode(void) {
    unsigned row = gfxp_preview_choice();
    return row < 2u ? row : 2u;
}

__attribute__((noinline)) unsigned gfxp_preview_level(void) {
    return __atomic_load_n(&gp_preview_mix, __ATOMIC_ACQUIRE);
}
unsigned gfxp_preview_status(void) {
    unsigned mode = gfxp_preview_mode();
    return (__atomic_load_n(&gp_pstate, __ATOMIC_ACQUIRE) & 254u) |
           (mode == 2u ? 256u : mode);
}
void gfxp_preview_report(unsigned event, unsigned choice);
/* Independent of pending intent. Only sample the current RAM values. */
extern void gfxp_preview_emit(unsigned a, unsigned b);
void gfxp_preview_report(unsigned event, unsigned choice) {
    /* Pending UI codes 0..5 belong to PREVIEW; 6..8 are DIAG strength.
     * Existing 6/10 choices 3..5 remain 50/75/100. Use 6/13 for new rows. */
    unsigned extra = choice - 3u < 3u;
    unsigned key = choice < 6u ? choice : choice < 9u ? choice - 3u : 7u;
    if (event <= 8u)
        gfxp_preview_emit(extra ? 13u : 10u, (event << 7) | (key << 4));
}

static PRO_ROOM_CODE void gp_trace_phase(unsigned state) {
    gfxp_preview_emit(11u, (state & 254u) << 3);
}

void gfxp_preview_select(unsigned choice) {
    if (choice > 5u || choice == gfxp_preview_choice()) return;
    gfxp_film_clear(0u);
    __atomic_store_n(&gp_pstate, 0u, __ATOMIC_RELEASE);
    if (choice == 5u) {
        /* Reset preview only. No dispatch to the confirmed LUT controls. */
        __atomic_store_n(&gp_preview_mix, 2u, __ATOMIC_RELEASE);
        choice = 2u;
    }
    __atomic_store_n(&gp_mode, choice, __ATOMIC_RELEASE);
}

/* The store can be the sole notification. Hold the last cursor choice
 * until OK/RIGHT, a normal return to I.Q., or the normal close callback.
 * A missing/wrong menu cannot start a choice. Never turn a different
 * child's pending cursor into a setting. No file, settings or LV request. */
static __attribute__((noinline)) void gp_preview_update(unsigned group, unsigned item, unsigned close) {
    unsigned old = gp_waiting - 1u;
    if (old >= 9u && (!group || (group == GP_AF_INFO && item < 9u))) return;
    unsigned choice = !group ? old : item >= gp_control_count(group) ? 9u :
                      group == GP_PREVIEW ? item : item < 9u ? old : item - 3u;
    if (s_store_depth || cancel_task() != UI_TASK) {
        if (group) gfxp_preview_report(6u, choice);
        return;
    }
    unsigned event = CANCEL_EVENT, code;
    unsigned confirm = event == EV_OK || event == EV_RIGHT;
    if (close == 2u || event == EV_BACK) {
        code = 2u;
        if (old < 9u) choice = old;
    } else if (!CANCEL_OPEN) {
        /* The closing callback can come after OPEN was cleared. New
         * stores still require an open menu; only old intent can settle. */
        if (group) {
            gfxp_preview_report(4u, choice);
            return;
        }
        if (!close) return;
        code = pro_card_applying() ? 7u : 1u;
    } else if (choice >= 9u) {
        code = 8u;
    } else if (group == GP_AF_INFO && item < 9u) {
        code = 3u;
    } else if (pro_card_applying()) code = 7u;
    else {
        const FujiMenuTable *expected = (const FujiMenuTable *)(const void *)
                                        (g_gfxp_tables + (choice < 6u ? 2152 : 1024));
        unsigned list = CANCEL_LIST;
        if (list == (uintptr_t)expected->parent && choice == old) code = 1u;
        else if (list != (uintptr_t)expected) code = 5u;
        else if (close) code = 1u;
        else if (!group) return;
        else if (confirm) {
            if (old >= 9u && group == GP_PREVIEW && item == gfxp_preview_choice()) return;
            code = 1u;
        } else {
            gp_waiting = (uint8_t)(choice + 1u);
            gfxp_preview_report(0u, choice);
            return;
        }
    }
    gp_waiting = 0u;
    /* A cursor-only exit may settle a selection but must not run RESET. */
    if (code == 1u && choice == 5u && !confirm) code = 3u;
    if (code == 1u) {
        if (choice < 6u) gfxp_preview_select(choice);
        else __atomic_store_n(&gp_preview_mix, choice - 6u, __ATOMIC_RELEASE);
        s_panel_open = 0u;
    }
    gfxp_preview_report(code, choice);
}

static void gp_panel(unsigned read) {
    if (gp_waiting) gp_preview_update(0u, 0u, 0u);
    if (!CANCEL_OPEN || cancel_task() != UI_TASK || s_store_depth) return;
    unsigned child = CANCEL_LIST == (uintptr_t)(g_gfxp_tables + 1024);
    if (child && s_panel_open) return;
    s_panel_open = 0u;
    if (!read) return;
    const volatile uint8_t *m = g_gfxp_tables;
    unsigned off = m[GP_BYTES-2] | ((unsigned)m[GP_BYTES-1] << 8);
    unsigned used = *(const volatile uint32_t *)&g_menu_str_used;
    if (off < 722u || used > sizeof(g_menu_str_pool) || off + 207u > used) return;
    volatile char *dst = g_menu_str_pool + off;
    static const char tag[] = "DIAG 0.26.03";
    for (unsigned i = 0; i < sizeof(tag); ++i)
        if (dst[(int)i - (int)sizeof(tag)] != tag[i]) return;
    static const uint8_t guards[] = {4,13,24,171,175,191,205};
    for (unsigned i = 0; i < sizeof guards; ++i)
        if (dst[guards[i]] != " /LDBD%"[i]) return;
    unsigned choice = gfxp_diag_look(0u), published = gfxp_diag_look(1u);
    gp_panel_looks(dst, choice, published);
    /* Never consume a pending selection from the diagnostic page. */
    static const char amounts[][4] = {" 50%"," 75%","100%","125%","150%","----"," OFF"};
    unsigned active = gfxp_strength_get(), req = gfxp_strength_request();
    if (!choice) active = 6u;
    else if (active > 4u || choice >= PRO_NAMED_LIMIT || (choice != published &&
             !(published >= 54u && published <= 58u && choice + 50u == published))) active = 5u;
    for (unsigned i = 0; i < 4u; ++i) dst[43u+i] = amounts[active][i];
    unsigned mix = gfxp_preview_level();
    for (unsigned i = 0; i < 3u; ++i) {
        dst[68u+i] = amounts[req < 5u ? req : 5u][i];
        dst[202u+i] = amounts[mix][i];
    }
    unsigned why = gfxp_diag_capture();
    dst[141] = why < 100u ? (char)('0' + why/10u) : '-';
    dst[142] = why < 100u ? (char)('0' + why%10u) : '-';
    /* Offsets in the existing panel. DX_DRIVE, DX_HDF and DX_VIDEO are
     * single-digit enums in the compact layout. Never truncate an overflow. */
    static const uint8_t offsets[][2] = {
        {72,81}, {75,88}, {78,93}, {29,39}, {49,57}, {53,61}, {97,108}, {101,117},
        {121,130}, {148,156}, {145,153}, {150,158}, {125,135}, {172,188}, {169,184}
    };
    for (unsigned i = 0; i < 15u; ++i) {
        unsigned n = i == 14u ? gfxp_diag_pending() : gfxp_diag_value(i);
        unsigned a = offsets[i][0], b = offsets[i][1];
        char hi = n < 100u ? (char)('0' + n/10u) : '-';
        char lo = n < 100u ? (char)('0' + n%10u) : '-';
        if (i == 2u || i == 9u || i == 11u) dst[a] = n >= 10u && n < 100u ? '?' : lo;
        else { dst[a] = hi; dst[a+1u] = lo; }
        if (i == 9u || i == 11u) dst[b] = dst[a];
        else { dst[b] = hi; dst[b+1u] = lo; }
    }
    gfxp_diag_recording(dst+161u);
    static const char names[][4] = {"WAIT","SAVE","OFF ","FULL","ERR ","STOP","----"};
    unsigned state = gfxp_bb_status();
    unsigned k = state < 6u ? state : 6u;
    dst[168] = "WSOFEX-"[k];
    for (unsigned j = 0; j < 4u; ++j) dst[178u+j] = names[k][j];
    extern void gfxp_video_panel(volatile char *);
    extern void gfxp_diag_bridge(volatile char *);
    gfxp_video_panel(dst);
    unsigned row = gfxp_preview_choice();
    const char *profile = row == 3u ? "D 120 MS" : row == 4u ? "D 300 MS" : "DEV MODE";
    for (unsigned i = 1u; i < 8u; ++i) dst[191u+i] = profile[i];
    dst[200] = dst[56]; /* same mode snapshot in rows 3 and 9 */
    gfxp_diag_bridge(dst+128u);
    dst[139]=' '; dst[140]='W';
    if (k==1u && (dst[184]!='0' || dst[185]!='0')) {
        dst[168]='Q';
        dst[178]='R'; dst[179]='A'; dst[180]='M'; dst[181]=' ';
    }
    s_panel_open = (uint8_t)child;
}

static uint32_t s_asked[PRO_CARD_KINDS];                    /* files on their way when the copy was made */
static uint8_t s_lut_list;
#include "pro_room.h"
/* pro_bank_look.c working film only. No STOCK_SET or saved menu code. */
#define GP_FILM_USE ((void (*)(uint32_t))0x0115FDC4u)
#define GP_FILM_RULE ((uint32_t (*)(uint32_t,uint32_t,uint32_t))0x0118AC24u)
#define GP_IN_USE (*(const volatile uint8_t *)0x01C97F31u)
#define GP_DIAL (*(const volatile uint8_t *)0x01CC0AA7u)

/* UI owns the working film across adjacent native B rows. Keep
 * the original non-STD indication even when STD is already borrowed. */
extern unsigned gfxp_trial_ticket(void);
static uint32_t gp_film_request;
static uint8_t gp_prior;
static uint8_t gp_reload;
static uint8_t gp_stock_row; /* UI: 1 + last actual stock highlight, 0 if none */
static uint8_t gp_native_dirty;  /* UI only. 1=non-STD row, 2=opening STD requested. */
enum { GP_ROLL = 3u };
static uint8_t s_opening;                                   /* the store with which stock opens a list */

/* SPDX-License-Identifier: GPL-2.0-only
 * The child can receive a cursor store then close with no OK store.
 * The UI owns the tentative value. DOTLCD only reads the optical flag.
 * Keep the persisted selection stable through previews and BACK.
 */
uint32_t gfxp_wall_pref;
extern void gfxp_wall_note(uint32_t, uint32_t);
extern uint32_t gfxp_wall_request(void);

static void panel_flip(void)
{
    unsigned enabled = __atomic_xor_fetch(&gfxp_wall_observe,1u,__ATOMIC_ACQ_REL);
    gfxp_wall_note(11u,enabled);
    if (gp_get(GP_PANEL)) (void)gfxp_wall_request();
    gp23_update_report();
}

/* Only leaving a list publishes the setting. A repeated OK on WALL
 * therefore cannot undo the cursor preview. */
__attribute__((noinline)) static void panel_leave(unsigned cancel)
{
    unsigned i=panel_trial;
    panel_trial=0u;
    if (i>=GP_N) {
        /* GP_N = highlighted, GP_N+1 = OK stored before the exit event.
         * Direct parent returns may have no second store. Close only once. */
        if (!cancel && (i>GP_N || CANCEL_EVENT==EV_OK) && !pro_card_applying() &&
            (!CANCEL_OPEN || CANCEL_LIST==s_copy_list ||
             CANCEL_LIST==(uintptr_t)((const FujiMenuTable *)(uintptr_t)s_copy_list)->parent)) {
            __atomic_fetch_add(&gfxp_fx24_on,1u,__ATOMIC_ACQ_REL);
            gp23_update_report();
        }
    } else if (i==GP_REPORT) {
        if (cancel) panel_flip();
    } else if (i && !cancel) {
        /* Keep all original codes 1..108. Extend with a second bank. */
        unsigned slot=gp_get(GP_LIB), motion=gp_get(GP_MOTION);
        uint32_t code=1u+gp_get(GP_PANEL)+(slot<6u ? 3u*slot+18u*motion :
            108u+3u*(slot-6u)+27u*motion);
        /* The worker may already have drained every cursor event. Enqueue a
         * fresh record after publication so the next page holds the new code. */
        if (__atomic_exchange_n(&gfxp_wall_pref,code,__ATOMIC_ACQ_REL)!=code)
            gfxp_bb_note(GFXP_BB_MENU,10u,code);
    }
}
static void panel_stage(unsigned i, unsigned v)
{
    if (panel_trial>=GP_N) panel_trial=0u;
    if (i>=GP_N || v>=k_gp_counts[i]) return;
    if (i==GP_REPORT) {
        unsigned on_row = v==3u;
        if (on_row != (panel_trial==GP_REPORT)) {
            panel_trial=on_row ? GP_REPORT : 0u;
            panel_flip();
        }
        /* Last table before the eight trailer bytes, five rows and sentinel. */
        if (v==4u && s_copy_list==(uintptr_t)(g_gfxp_tables+GP_BYTES-8u-32u-6u*56u))
            panel_trial=GP_N+(CANCEL_EVENT==EV_OK);
    } else if (i==GP_PANEL || i==GP_LIB || i==GP_MOTION) {
        panel_trial=i;
    }
}

/* Before anything of the outermost store is written. OK and RIGHT confirm what was chosen so far. */
static uint32_t s_film;                                     /* stock's own film when the copy was made */
static void cancel_begin(uint16_t disp_grp) {
    MenuCopy now;
    uint32_t list = pro_card_applying() ? 0u : cancel_list();                          /* a finished file is no choice in this list */
    if (panel_trial && list!=s_copy_list) panel_leave(CANCEL_EVENT==EV_BACK);
    uint32_t type = list ? ((const FujiMenuTable *)(uintptr_t)list)->menu_type : 0u;
    uint32_t event = type == 2u || type == 13u ? 0u : CANCEL_EVENT;                    /* RIGHT is a step in the Q menu and in DRIVE */
    uint32_t had = __atomic_load_n(&s_copy_valid, __ATOMIC_ACQUIRE) && s_copy_list == list;
    s_opening = list && !had && !is_film_sim_group(disp_grp) && (event == EV_OK || event == EV_RIGHT);
    if (!list) { __atomic_store_n(&s_copy_valid, 0u, __ATOMIC_RELEASE); return; }
    cancel_read(&now);
    if (__atomic_load_n(&s_copy_valid, __ATOMIC_ACQUIRE) && s_copy_list == list && event != EV_OK && event != EV_RIGHT &&
        cancel_same(&now, &s_after)) return;
    __atomic_store_n(&s_copy_valid, 0u, __ATOMIC_RELEASE);
    s_before = now;
    if (is_film_sim_group(disp_grp)) s_film = stock_menu_get(disp_grp);
    gfxp_preserve_lut();
    pro_card_asked(s_asked);
    gp_film_request = gp_reload = gp_stock_row = gp_native_dirty = 0u;
    s_copy_list = list;
    s_lut_list = disp_grp == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT;
    s_copy_fn = is_film_sim_group(disp_grp) ? 3u : type == 3u || list == FUJI_TBL_DRIVE_ADDR ? 1u : type == 2u ? 2u : 0u;
    __atomic_store_n(&s_copy_valid, 1u, __ATOMIC_RELEASE);
}

/* Stock opens a list by storing the row in use. Nothing is read for that. */
static uint32_t card_kept(uint32_t idx, uint32_t v) { return s_opening && s_before.state[idx] == v; }

/* May this build and the camera's present size and rate have the old value? Asked before anything is written. */
static uint32_t cancel_value_ok(uint32_t idx, uint32_t v) {
    if (idx == PRO_MENU_SOFT_SLEEP) return 0u;
#ifdef PRO_USB_DIAGNOSTICS
    if (idx == PRO_MENU_USB_DIAG) return 0u;
#endif
    if (idx == PRO_MENU_ASYNC_CLARITY) {
#ifdef PRO_CLARITY_AHEAD
        if (v == CLARITY_AHEAD_SAVED) return 1u;
#endif
        return v == 0u;
    }
#ifndef PRO_USB_SSD
    if (idx == PRO_MENU_USBC_TETHER_UVC && v > 1u) return 0u;
#endif
    if ((idx == PRO_MENU_PRO_VID_BITRATE || (idx == PRO_MENU_PRO_RECORD_MODE && v == 7u)) &&
        movie_choice_blocked((uint16_t)(PRO_DGRP_BASE + idx), v, 0u)) return 0u;
    return menu_option_available(idx, v);
}

static uint32_t cancel_movie_ok(const MenuCopy *b, const MenuCopy *a) {
    uint32_t br = b->movie[0], pix = b->movie[1], fps = b->movie[2];
    if (b->movie[3] != a->movie[3]) return 0u;                          /* no list of ours sets it */
    if (br != a->movie[0] && br && movie_choice_blocked(FUJI_DGRP_MOVIE_BITRATE, br, 0u)) return 0u;
    if (pix != a->movie[1] && pix) {
        if (!IS_GATE_ROW(pix) || !HAS_GATE_ROW(pix) || FUJI_UI_BLOCK[0] != 44u || FUJI_UI_BLOCK[0x6c] != 8u ||
            FUJI_UI_BLOCK[0x70] != 2u ||
            pro_movie_rate(FUJI_UI_BLOCK) > (uint32_t)(pix == PRO_MOV_PIX_FULL ? PRO_GATE_FULL_LAST : PRO_GATE_43_LAST)) return 0u;
    }
    if (fps != a->movie[2] && fps)
        return fps == PRO_MOV_FPS_VAL_BASE && HAS_75P && fhd_shown() && pro_movie_rate(FUJI_UI_BLOCK) == FUJI_MOV_FPS_5994;
    return 1u;
}

static void cancel_restore(uint32_t back_kind) {
    const MenuCopy *b = &s_before, *a = &s_after;
    for (uint32_t i = 0; i < PRO_VALUE_COUNT; ++i)
        if (b->state[i] != a->state[i] && !cancel_value_ok(i, b->state[i])) return;
    uint32_t film = b->state[CP_MODE(pro_film_sim_mode)], new_film = film != a->state[CP_MODE(pro_film_sim_mode)];
    if (new_film && film && unsupported_row(FUJI_DGRP_FILM_SIM, film)) return;
    if (!cancel_movie_ok(b, a)) return;
    /* The only step that can refuse, and it writes nothing then. */
    if ((b->mf_mode != a->mf_mode || b->mf_option != a->mf_option) && !pro_mf_select(b->mf_mode, b->mf_option)) return;
#ifdef PRO_SAVED_SERIES
    (void)pro_ser_select(b->ser_mode, b->ser_option);                   /* a pair that was set before: always taken */
#endif

    for (uint32_t i = 0; i < DRIVE_MODES; ++i) s_drive_last[i] = b->drive[i];
    pro_lens_values((int8_t *)(uintptr_t)b->lens, 1u);                  /* before the option that uses it */
    for (uint32_t i = 0; i < AFOPT_COUNT; ++i)
        if (b->af[i] != a->af[i]) __atomic_store_n(g_pro_af_option + i, b->af[i], __ATOMIC_RELEASE);
    for (unsigned i = 0; i < GP_N; ++i)
        if (b->gp[i] != a->gp[i]) gp_store(i, b->gp[i]);
    s_rate_chosen = b->rate;
    s_rate_play = b->rate_play;
    for (uint32_t i = 0; i < 4u; ++i)
        if (b->movie[i] != a->movie[i]) __atomic_store_n(PRO_VID_BR_MODE_PTR + i, b->movie[i], __ATOMIC_RELEASE);
    for (uint32_t i = 0; i < sizeof b->state; ++i)
        if (b->state[i] != a->state[i]) __atomic_store_n(&g_pro_menu_state.values[0] + i, b->state[i], __ATOMIC_RELEASE);
    if (b->base != a->base) __atomic_store_n(PRO_FSIM_LAST_BASE_PTR, b->base, __ATOMIC_RELEASE);
    __atomic_add_fetch(&g_pro_menu_state.commit_count, 1u, __ATOMIC_RELAXED);
    pro_menu_dmb_sy();

    /* What the store hook does after such a choice. */
#define CHANGED(idx) (b->state[idx] != a->state[idx])
    if (CHANGED(PRO_MENU_GLASS_EFFECT)) gfx_pro_ui_set_glass((uint8_t)(b->state[PRO_MENU_GLASS_EFFECT] != 0u));
    if (CHANGED(PRO_MENU_STARLIGHT_MODE)) gfx_pro_ui_set_starlight((uint8_t)(b->state[PRO_MENU_STARLIGHT_MODE] != 0u));
    if (CHANGED(PRO_MENU_TIMECODE) && gfx_pro_tc_set_menu_mode) gfx_pro_tc_set_menu_mode(b->state[PRO_MENU_TIMECODE]);
    if (CHANGED(PRO_MENU_AUDIO_PRO_DSP) && gfx_pro_audio_filter_chosen) gfx_pro_audio_filter_chosen();
    if (CHANGED(PRO_MENU_CUSTOM_3D_LUT) || CHANGED(PRO_MENU_FLOG2_GAMUT) || new_film) {
        gfxp_look_changed();
        if (pro_bank_copy) pro_bank_copy((uint8_t *)(uintptr_t)b->bank, 1u);
        if (pro_bank_rest) pro_bank_rest();
    }
    if (CHANGED(PRO_MENU_CUSTOM_3D_LUT) || CHANGED(PRO_MENU_FLOG2_GAMUT) || CHANGED(PRO_MENU_CUSTOM_RECIPES) || new_film)
        refresh_live_view();                                           /* or the look just taken back stays on the screen */
    /* The movie size and rate are not sent from here. Stock asks the gate about the row in use next (mode 3) and then
     * sends them itself. A second request leaves the menu page empty, or the size just left on the screen. */
#undef CHANGED
    if (back_kind) {
        gfxp_bb_note(GFXP_BB_MENU,7u,back_kind);
        gfxp_bb_restored(s_asked[PRO_CARD_LUT]);
        gfxp_bb_looks();
    }
}

/* A value-list store can be the only notification of a choice. The
 * actual setting remains the published table's level. Only the UI task
 * owns this trial and its last request, including a deferred BACK. */
static struct {
    uint32_t list, where;
    uint8_t choice, before, trial;
} s_level;
static uint32_t s_level_request;  /* 0 = none, otherwise index + 1 */

__attribute__((used,noinline)) uint32_t gfxp_strength_request(void) {
    uint32_t n = __atomic_load_n(&s_level_request, __ATOMIC_ACQUIRE);
    return n ? n - 1u : 100u;
}

static void level_queue(uint32_t v) {
    __atomic_store_n(&s_level_request, v == gp_level_current(v) ? 0u : v+1u, __ATOMIC_RELEASE);
}

/* close: 0 ordinary UI turn, 1 leaving normally, 2 BACK. No wait, no
 * synthetic key, no transfer from the worker, no change in capture gates. */
static void level_check(uint32_t close) {
    if (gp_waiting) gp_preview_update(0u, 0u, close);
    if ((!s_level.trial && !s_level_request) || s_store_depth ||
        pro_card_applying() || cancel_task() != UI_TASK) return;
    if (s_level.choice != gfxp_diag_look(0u) || s_level.where != gfxp_level_position()) {
        s_level.trial = 0u;
        __atomic_store_n(&s_level_request, 0u, __ATOMIC_RELEASE);
        return;
    }
    if (s_level.trial && (close || !CANCEL_OPEN || CANCEL_LIST != s_level.list)) {
        s_level.trial = 0u;
        if (close == 2u || CANCEL_EVENT == EV_BACK) {
            gfxp_bb_note(GFXP_BB_MENU, 7u, 1u);
            level_queue(s_level.before);
        }
    }
    uint32_t v = gfxp_strength_request();
    if (v > 16u) return;
    ++s_store_depth;
    if (gfxp_strength_store(v)) {
        __atomic_store_n(&s_level_request, 0u, __ATOMIC_RELEASE);
        gfxp_look_changed();
        if (v < 5u) gfxp_bb_menu(GP_STRENGTH_GROUP, v, 8u);
        refresh_live_view();
    }
    --s_store_depth;
}

static void level_select(uint32_t v) {
    if (!CANCEL_OPEN || s_store_depth || pro_card_applying() || cancel_task() != UI_TASK) return;
    uint32_t event = CANCEL_EVENT;
    if (event == EV_BACK) { level_check(2u); return; }
    uint32_t current = gp_level_current(v);
    uint32_t choice = gfxp_diag_look(0u);
    if (!choice || choice == 100u) return;
    if (s_level.trial && (s_level.list != CANCEL_LIST || choice != s_level.choice ||
                          s_level.where != gfxp_level_position())) level_check(1u);
    /* A pending restore belongs to the control that queued it. */
    uint32_t pending = gfxp_strength_request();
    if (pending <= 16u && (pending < 5u) != (v < 5u)) return;
    if (!s_level.trial) {
        /* Opening the row stores its current index. Leave a prior deferred
         * request alone until a different choice is actually visited. */
        if (v == current) return;
        s_level.list = CANCEL_LIST;
        s_level.where = gfxp_level_position();
        s_level.choice = (uint8_t)choice;
        s_level.before = (uint8_t)current;
        s_level.trial = 1u;
    }
    if (v != (pending <= 16u ? pending : current)) {
        if (v < 5u) gfxp_bb_menu(GP_STRENGTH_GROUP, v, 4u);
        level_queue(v);
    }
    if (event == EV_OK || event == EV_RIGHT) s_level.trial = 0u;
    level_check(0u);
}

/* From the get and gate hooks. By then stock has its own values back. */
/* A closing OK can follow a cursor store without another store. */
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
    level_check(0u);
    if (panel_trial && !s_store_depth && (!CANCEL_OPEN || CANCEL_LIST!=s_copy_list) &&
        cancel_task()==UI_TASK) panel_leave(CANCEL_EVENT==EV_BACK);
    if (!__atomic_load_n(&s_copy_valid, __ATOMIC_ACQUIRE)) return;
    if (!CANCEL_OPEN && !(s_lut_list && CANCEL_EVENT == EV_BACK && cancel_task() == UI_TASK)) {
        __atomic_store_n(&s_copy_valid, 0u, __ATOMIC_RELEASE);
        return;
    }
    if (cancel_task() != UI_TASK || s_store_depth || cancel_list() == s_copy_list) return;
    MenuCopy now;
    cancel_read(&now);
    uint32_t back = !s_copy_fn && CANCEL_EVENT == EV_BACK && cancel_same(&now, &s_after);
    if (__atomic_exchange_n(&s_copy_valid, 0u, __ATOMIC_ACQ_REL) && back) {
        pro_card_back(s_asked);
        ++s_store_depth;                    /* a store by the stock code called here must not start a copy */
        cancel_restore(1u);
        --s_store_depth;
    }
}

/* 0x0215BCEC, a menu or a list on a key opens (0), and 0x0215BD04, it closes: 0 = stock keeps its settings,
 * 1 = it takes them back. A copy ends here either way, so the same list opened again starts anew. */
void gfx_pro_menu_closing(uint32_t back) {
    if (tc_wait_ok) tc_confirm(back);
    if (panel_trial && !s_store_depth && cancel_task()==UI_TASK)
        panel_leave(back || CANCEL_EVENT==EV_BACK);
    gfxp_bb_ui(0u);
    gfxp_film_clear(back);
    ((void (*)(uint32_t))0x0117390Cu)(back);
    if (cancel_task() != UI_TASK || s_store_depth) return;
    s_panel_open = 0u;
    level_check(back == 1u ? 2u : 1u);
    uint32_t had = __atomic_exchange_n(&s_copy_valid, 0u, __ATOMIC_ACQ_REL);
    /* Direct BACK may have no intervening parent GET or GATE. A confirmed
     * LUT has already closed this snapshot and must survive the exit. */
    uint32_t lut_back = had && !s_copy_fn && s_lut_list && (back == 1u || CANCEL_EVENT == EV_BACK);
    if (!back && !lut_back) {
        /* An immediate exit may have no subsequent GET/GATE in Live View. */
        if (pro_card_due()) { gfxp_bb_result(); pro_card_apply(!CANCEL_OPEN); }
        return;
    }
    if (!lut_back && (!had || back != 1u || s_copy_fn != 1u || cancel_list() != s_copy_list)) return;
    MenuCopy now;
    cancel_read(&now);
    if (!cancel_same(&now, &s_after)) {
        if (lut_back && gp_film_request && gp_film_request != s_asked[PRO_CARD_LUT] &&
            gp_film_request == gfxp_trial_ticket()) pro_card_drop(PRO_CARD_LUT);
        return;
    }
    pro_card_back(s_asked);
    ++s_store_depth;
    cancel_restore(lut_back ? 1u : 2u);
    --s_store_depth;
}

/* 0x0215BD44: a value list of the Q menu closes with key 0x22 (BACK) or 0x24, the two with which stock takes its own
 * values back. The tiles are the open list by now. */
void gfx_pro_menu_q_back(void) {
    uint32_t ui = cancel_task() == UI_TASK && !s_store_depth, back = 0u;
    if (ui && __atomic_exchange_n(&s_copy_valid, 0u, __ATOMIC_ACQ_REL) && s_copy_fn == 2u &&
        CANCEL_LIST == (uint32_t)(uintptr_t)((const FujiMenuTable *)(uintptr_t)s_copy_list)->parent) {
        MenuCopy now;
        cancel_read(&now);
        back = cancel_same(&now, &s_after);
    }
    if (ui) ++s_store_depth;
    ((void (*)(void))0x02153ED0u)();                                    /* stock takes its own values back first */
    if (back) {
        pro_card_back(s_asked);
        cancel_restore(3u);
    }
    if (ui) --s_store_depth;
}

/* After cancel_check. A file is complete: the UI task repeats the choice here, unless BACK could still cancel one. */
static void card_check(void) {
    if (!pro_card_due() || cancel_task() != UI_TASK || s_store_depth || __atomic_load_n(&s_copy_valid, __ATOMIC_ACQUIRE)) return;
    gfxp_bb_result();
    pro_card_apply(!CANCEL_OPEN);
}

void gfxp_lut_ui_received(void) {
    gp_scroll_ui(0u);
    level_check(0u);
    if (s_store_depth || (!(s_lut_list && s_copy_valid) && !pro_card_due()) ||
        cancel_task() != UI_TASK) return;
    /* A cursor-only selection becomes final when the stock list is left.
     * Handle BACK before considering a preview, even without a parent GET. */
    if (s_lut_list && s_copy_valid && (!CANCEL_OPEN || CANCEL_LIST != s_copy_list)) cancel_check();
    if (!pro_card_due()) return;
    if (CANCEL_OPEN) {
        if (!s_copy_valid) gfxp_lut_early();
        return;
    }
    uint32_t requests[PRO_CARD_KINDS];
    pro_card_asked(requests);
    if (requests[PRO_CARD_LUT]) card_check();
}

/* A row that needs a file was stepped on or chosen. Its file is still read, or was refused: what was on when the list was
 * opened is on again, and not the row the cursor came over on its way. A good file is chosen later, by pro_card_apply. */
static uint32_t card_waits(uint16_t disp_grp, uint32_t item_val, uint32_t handled) {
    /* In a film list stock has stored the films on the way itself, so it stores the earlier one now (2 + value). */
    const uint32_t film = is_film_sim_group(disp_grp) && item_val == PRO_FSIM_VAL_USER_CUBE_LUT;
    const uint32_t kind = film ? PRO_CARD_LUT : is_pro_dgrp(disp_grp) ? card_kind((uint32_t)disp_grp - PRO_DGRP_BASE) : PRO_CARD_KINDS;
    if (kind == PRO_CARD_KINDS || s_opening || !s_copy_valid || !pro_card_row(kind)) return handled;
    /* USER sits between STD and W+. During a B scroll, replaying the
     * opening snapshot here can resurrect the old colour AND the old
     * CUSTOM setting after an explicit stock highlight. Preserve the
     * latest accepted stock continuation. A real USER selection still
     * uses the original file/rollback path, including a failed read. */
    if (film && disp_grp == FUJI_DGRP_FILM_SIM && gp_stock_row &&
        CANCEL_EVENT != EV_OK && CANCEL_EVENT != EV_RIGHT && CANCEL_EVENT != EV_BACK &&
        !pro_card_applying() && gfxp_preview_mode() == 2u) {
        gp_native_dirty = 1u;
        return 1u + gp_stock_row;
    }
    cancel_read(&s_after);
    cancel_restore(0u);
    return film ? 2u + s_film : handled;
}

/* Run in the card worker, after the last page closed, never while scrolling.
 * A current-session choice supersedes a slow read. Publish mode last. */
unsigned gfxp_wall_restore(uint32_t code)
{
    uint32_t zero = 0u;
    if (code-1u>=270u || CANCEL_OPEN) return 0u;
    if (__atomic_compare_exchange_n(&gfxp_wall_pref,&zero,code,0,
                                     __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
        unsigned ext=code>108u;
        unsigned val=code-1u-(ext?108u:0u), mode=val%3u;
        __atomic_store_n(s_gfxp_values+GP_LIB,ext ? 6u+(val/3u)%9u : (val/3u)%6u,__ATOMIC_RELEASE);
        __atomic_store_n(s_gfxp_values+GP_MOTION,ext ? val/27u : val/18u,__ATOMIC_RELEASE);
        __atomic_store_n(s_gfxp_values+GP_PANEL,mode?mode:0x80u,__ATOMIC_RELEASE);
        gfxp_wall_note(10u,code);
    }
    return 1u;
}

/* Stores nest: a movie size can store a rate first. */
uint32_t gfx_pro_hook_menu_commit(uint16_t disp_grp, uint32_t item_val) {
    /* A hover, a delayed store or an unrelated popup cannot arm DIRECT. */
    if (tc_wait_ok && !s_store_depth && cancel_task()==UI_TASK) tc_wait_ok=0;
    if (disp_grp==0x80du && item_val==3u) {
        if (!CANCEL_OPEN || CANCEL_LIST!=(uintptr_t)g_gfxp_tables ||
            s_store_depth || cancel_task()!=UI_TASK || pro_card_applying()) return 1u;
        if (CANCEL_EVENT!=EV_OK) {
            tc_wait_ok=CANCEL_EVENT!=EV_BACK && gp_get(GP_TOUCH)!=3u;
            return 1u;
        }
    }
    if (gp_control_row(disp_grp,item_val)) {

        if (disp_grp == GP_AF_INFO && item_val >= 12u) {
            if (!s_store_depth && CANCEL_OPEN && cancel_task() == UI_TASK &&
                CANCEL_LIST == (uintptr_t)(g_gfxp_tables+1024)) {
                gp_waiting = 0u;
                if (item_val < 16u && CANCEL_EVENT == EV_OK) {
                    unsigned i = (item_val-12u)/2u;
                    __atomic_store_n(ui25_settings+i, (uint8_t)(item_val&1u), __ATOMIC_RELEASE);
                }
            }
            return 1u;
        }
        if (gp_info(disp_grp)) gp_preview_update(disp_grp, item_val, 0u);
        if (disp_grp == GP_AF_INFO) gp_panel(1u);
        return 1u;
    }
    if (gp_strength_row(disp_grp,item_val)) {
        if (gp_level_option(disp_grp,item_val) &&
            CANCEL_LIST == (uintptr_t)(g_gfxp_tables + (item_val < 5u ? 1784u : 2576u)))
            level_select(item_val);
        return 1u;
    }
    uint32_t ui = cancel_task() == UI_TASK;
    if (ui && !s_store_depth++) cancel_begin(disp_grp);
    uint32_t film_lut = ui && s_store_depth == 1u && !pro_card_applying() &&
        is_film_sim_group(disp_grp) &&
        !(disp_grp == FUJI_DGRP_FILM_SIM && item_val - PRO_FSIM_VAL_BASE < 2u) &&
        (item_val - PRO_FSIM_VAL_BASE < 3u ||
        (disp_grp == FUJI_DGRP_FILM_SIM && item_val == PRO_FSIM_VAL_USER_CUBE_LUT));
    if (film_lut && s_copy_valid) { s_lut_list = 1u; s_copy_fn = 0u; }
    if (ui && s_store_depth == 1u && CANCEL_OPEN && !pro_card_applying()) {
        uint32_t key = CANCEL_EVENT;
        unsigned candidate = film_lut && item_val != PRO_FSIM_VAL_USER_CUBE_LUT ? item_val :
            disp_grp == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT ? gp_film_action(item_val) : 0u;
        if (candidate && !s_opening && key != EV_OK && key != EV_RIGHT) {
            __atomic_store_n(&gp_pstate,
                ((candidate - PRO_FSIM_VAL_BASE + 1u) << 1) | 8u |
                (film_lut ? 0u : 128u) | ((GP_IN_USE || gp_prior) ? 64u : 0u), __ATOMIC_RELEASE);
            gp_trace_phase(__atomic_load_n(&gp_pstate, __ATOMIC_ACQUIRE));
        }
        gfxp_bb_menu(disp_grp, item_val,
                     s_opening ? 3u : key == EV_OK ? 5u : key == EV_RIGHT ? 6u : 4u);
    }
    uint32_t handled = menu_store(disp_grp, item_val);
    /* A forwarded pixel request only. Never issue a second camera store. */
    if (!handled && disp_grp==FUJI_DGRP_MOVIE_PIXEL && item_val<6u && ui &&
        s_store_depth==1u && !pro_card_applying() && CANCEL_OPEN && CANCEL_EVENT!=EV_BACK)
        gfxp_bb_note(GFXP_BB_VIDEO,16u,item_val);
    if (ui && s_store_depth == 1u && !handled && disp_grp == FUJI_DGRP_FILM_SIM &&
        item_val <= FUJI_FSIM_STOCK_VAL_MAX && s_copy_valid && CANCEL_OPEN &&
        !s_opening && !pro_card_applying() && CANCEL_EVENT != EV_BACK &&
        CANCEL_EVENT != EV_OK && CANCEL_EVENT != EV_RIGHT) {
        gp_stock_row = (uint8_t)(item_val + 1u);
        gp_native_dirty = item_val != 0u;
    }
    if (ui && s_store_depth==1u && !s_opening && CANCEL_OPEN)
        panel_stage(gp_index(disp_grp),item_val);
    if (ui && s_store_depth == 1u) handled = card_waits(disp_grp, item_val, handled);
    if (ui && s_store_depth == 1u && !card_kept(PRO_MENU_CUSTOM_3D_LUT, item_val) && !pro_card_applying() &&
        disp_grp == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT &&
        (item_val <= 2u || pro_named_slot(item_val) || (!s_opening && gp_film_action(item_val))) && CANCEL_EVENT == EV_OK)
        __atomic_store_n(&s_copy_valid, 0u, __ATOMIC_RELEASE);
    if (film_lut && s_copy_valid) gp_film_request = gfxp_trial_ticket();
    if (film_lut && (CANCEL_EVENT == EV_OK || CANCEL_EVENT == EV_RIGHT))
        __atomic_store_n(&s_copy_valid, 0u, __ATOMIC_RELEASE);
    if (ui && !--s_store_depth) { s_opening = 0u; cancel_read(&s_after); }
    if (ui && !s_store_depth && (is_film_sim_group(disp_grp) ||
        disp_grp == PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT)) {
        gfxp_bb_looks();
        gp_scroll_ui(1u);
    }
    return handled;
}
#define MENU_STORE static uint32_t menu_store
#else
static void gp_panel(unsigned read) { (void)read; }
static void cancel_check(void) {}
static void card_check(void) {}
enum { s_opening = 0 };
static uint32_t card_kept(uint32_t idx, uint32_t v) { (void)idx; (void)v; return 0u; }
static uint32_t menu_store(uint16_t disp_grp, uint32_t item_val);
uint32_t gfx_pro_hook_menu_commit(uint16_t disp_grp, uint32_t item_val) { return menu_store(disp_grp, item_val); }
#define MENU_STORE static uint32_t menu_store
#endif
