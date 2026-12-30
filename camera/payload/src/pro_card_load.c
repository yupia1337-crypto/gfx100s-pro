#include "lut_look.h"
/* SPDX-License-Identifier: GPL-2.0-only
 * See pro_card_load.h. No power or sleep code here: the loader looks at stock's mode bytes between two steps. */
#include "pro_card_load.h"
#include "pro_named_lut.h"
#include "pro_hw_lut_rawconv.h"
#include "pro_room.h"
#include "gfxp_diag.h"
unsigned gfxp_diag_words[DX_COUNT];

#ifdef PRO_CARD_FILES
const uint32_t g_pro_card_reader = 1u;

#ifndef PRO_CARD_SIM                    /* the host test has its own */
#include "pro_sd_ready.h"
#define RD8(a)  (*(const volatile uint8_t *)(uintptr_t)(a))
#define RD16(a) (*(const volatile uint16_t *)(uintptr_t)(a))
#define RD32(a) (*(const volatile uint32_t *)(uintptr_t)(a))
#define TICKS   RD32(0x0005C104u)       /* 10 ms */
#define FENCE() __asm__ volatile("dmb sy" ::: "memory")
#define FS_MOUNTED    ((uint32_t (*)(uint32_t))0x012B2664u)
#define FS_OPEN       ((uint32_t (*)(void (*)(int32_t, uint32_t), const char *, uint32_t))0x012B30B4u)
#define FS_READ       ((void (*)(void (*)(int32_t, uint32_t), uint32_t, uint32_t, void *))0x012B3190u)
#define FS_CLOSE      ((void (*)(void (*)(int32_t, uint32_t), uint32_t, uint32_t, uint32_t))0x012B3320u)
#define FS_SEEK       ((void (*)(void (*)(int32_t, uint32_t), uint32_t, uint64_t, uint32_t))0x012B33D8u)
#define FS_FIND_FIRST ((void (*)(uint32_t, void (*)(int32_t), void *, const char *, const char *))0x012B36E0u)
#define FS_FIND_NEXT  ((void (*)(uint32_t, void (*)(int32_t), void *))0x012B373Cu)
#define MSG_SEND      ((int32_t (*)(uint32_t, const void *))0x012B6C9Cu)                /* never waits */
#define MSG_RECEIVE   ((int32_t (*)(uint32_t, void *, uint32_t))0x012B6EE8u)
#define UI_COMMIT     ((void (*)(uint32_t, uint32_t))0x0215DEBCu)                       /* what stock's menu calls */
#define UI_TAKE_ALL   ((void (*)(uint32_t))0x01195BA0u)     /* take all settings into use, as after a menu choice */
#define UI_FREE       ((uint32_t (*)(void))0x0210098Cu)     /* no photo is being taken or saved */
#define CARD_STUCK    g_pro_card_stuck
#define CARD_FREE     pro_card_free
#define CARD_TAKE     pro_card_take
#define CARD_GIVE     pro_card_give
#endif

enum { TASK = 146, AT_END = 8 };                            /* stock's answer to a read at the end of a file */
enum { MISSING = 6, FULL = 8 };                             /* to an open: no such file or folder, both places taken */
enum { IO_MS = 4000, JOB_MS = 60000, LOST_MS = 70000, TURN_MS = 100, NEWS_MS = 20000 };
enum { PIECE = 8192, SLICE = 2048 };                       /* one read, and the text between two looks at the camera */
enum { OTHER = -100 };                                      /* the choice no longer counts */
enum { FILM = 0x451, MOVIE_FILM = 0x454 };

typedef struct { uint16_t id; uint8_t from, to; uint32_t len; void *data; } Msg;
enum { WAKE = 0x18F7 };                                     /* stock's three start at 0x18F4 */

/* One request for each kind. The UI task writes all but `done` and `rc`. seq is odd during a change. */
typedef struct {
    volatile uint32_t seq, want, done;
    volatile int32_t rc;
    uint32_t last;                                          /* the number of the last request, also after `want` is taken back */
    uint32_t group, value, asked, where;
    char path[PRO_NAMED_PATH];
} Ask;
static Ask s_ask[PRO_CARD_KINDS];

/* UI task only. */
static uint32_t s_number;
static uint8_t s_using, s_reason[PRO_CARD_KINDS];
static volatile uint8_t s_due;                              /* a request is answered: set by the loader, taken back by the UI task */

/* The load-test task writes it, starts a call and waits. While `busy`, the card task owns it, but for `given_up`. */
static struct {
    volatile uint32_t busy, given_up;
    int32_t status;                                         /* -1: not read */
    uint32_t step, drive, file, offset, len, count, since;
    int32_t opened;                                         /* the answer to the open */
} s_io;
static struct { uint32_t kind, want, since; } s_job;
static uint32_t s_size[PRO_CARD_KINDS];
static char s_text[PRO_CARD_KINDS][PRO_CARD_TEXT], s_path[64];
static ProCubeStream s_cube;
static _Alignas(64) uint8_t s_piece[PIECE], s_entry[192];
/* The table in use and the one to fill. */
enum { LUT_WORDS = PRO_HWLUT_NODE_COUNT * 4u };
static _Alignas(64) uint16_t s_lut_a[LUT_WORDS];
PRO_ROOM_BSS static uint16_t s_lut_b[LUT_WORDS];               /* one here and one in the room: 32 KB each */
static uint16_t *spare_lut(void) { return gfx_pro_hwlut_card_lut() == s_lut_a ? s_lut_b : s_lut_a; }

#include "gfxp_lut.inc"
#include "color_grid.h"

static uint32_t ms(void) { return TICKS * 10u; }
static int32_t wake(void) {
    Msg m = { WAKE, 0, TASK, 0, 0 };
    return MSG_SEND(TASK, &m);
}

/* ---- What the camera is doing ---- */
static uint32_t shooting(uint32_t mode) { return mode == 3u || mode == 5u; }    /* and its menu */

/* Not in Playback, not while the camera changes to it or switches off, not in a clip. */
#include "gfxp_blackbox.h"
#if !defined(PRO_CARD_SIM) || defined(GFXP_CAPTURE_WRITER_TEST)
#include "pro_soft_sleep.h"
static uint32_t gfxp_bb_final;
static void bb_abort_scan(void);
#endif
static uint32_t allowed(void) {
#if !defined(PRO_CARD_SIM) || defined(GFXP_CAPTURE_WRITER_TEST)
    if (__atomic_load_n(&gfxp_bb_final, __ATOMIC_ACQUIRE) ||
        RD8(PRO_SS_FW_REASON_KEY_PWR_FLAG_ADDR)) return 0u;
#endif
    uint32_t mode = RD8(0x01CBFC98u), next = RD8(0x01CBFC9Bu), clip = RD32(0x02F3BDECu);
    if (!shooting(mode) || (next && !shooting(next))) return 0u;
    if (clip && clip != 0xFFFFFFFFu) return 0u;                                 /* stock's list of open clips */
    return RD16(0x01CC6424u) != 0x208u && !(mode == 3u && (RD32(0x01CBF518u) & 0x04000000u));
}

/* The dial (P, A, S, M, C1 to C6) and the movie switch. */
static uint32_t where(void) { return RD8(0x01CC0AA7u) | (RD32(0x01CBF518u) & 0x04000000u); }

static volatile uint32_t wall_reading;
static int32_t stop(void) {
    if (wall_reading)
        return allowed() && !RD8(0x03381591u) && ms()-s_job.since < 1200u
             ? 0 : PRO_HWLUT_SD_ERR_BUSY;
    if (s_ask[s_job.kind].want != s_job.want) return OTHER;
    if (!allowed()) return PRO_HWLUT_SD_ERR_BUSY;
    return ms() - s_job.since > JOB_MS ? PRO_HWLUT_SD_ERR_IO : 0;
}

/* ---- The card ---- */
/* Stock hangs or jumps to nowhere when it is given a card that is gone, so ask right before every call. */
static uint32_t ready(uint32_t drive) { 
    const uint32_t mounted = FS_MOUNTED(drive) == 4u;
    const uint32_t ok = mounted && pro_sd_mapped(drive);
    if (drive=='A') {
        dx_state(DX_DRIVE, ok ? 1u : mounted ? 2u : 0u);
        if (!ok) dx_busy(5u);
    }
    return ok;
 }

/* Stock can hold only two files of a card open (0x00E31AC0), and its photo saver needs them: without one it gives the
 * photo up. So only one file of all our features is open at a time (CARD_TAKE), and here never for longer than one piece:
 * open, seek, read, close. Each answer starts the next step in the card task, which also closes the file when nobody waits
 * any more. A handle is never kept: stock numbers them from the start again after every mount.
 * Stock drops a call without a word when the 48 places of the card task's queue are full. Then no answer comes, and
 * nothing of ours uses the card again before a restart. */
enum { OPEN, SEEK, READ, CLOSE, FIND };

static void finish(uint32_t closed) {                       /* closed 0: the file may stay open, so no other one of ours */
    if (closed) CARD_GIVE(); else CARD_STUCK = 1u;
    FENCE();
    s_io.busy = 0u;
    wake();
}

static void next(int32_t status, uint32_t value) {          /* card task */
    uint32_t step = s_io.step;
    if (step == OPEN) {
        s_io.file = status ? 0u : value;                    /* for a missing file stock takes the handle back itself */
        s_io.opened = status ? status : value ? 0 : -1;
        if (!s_io.file) { finish(status != 0); return; }    /* open without a handle: nobody can close it */
    } else if (step == READ) {
        s_io.status = status == AT_END ? 0 : status;
        s_io.count = status ? 0u : value;
    } else if (step == CLOSE) {
        if (status) s_io.status = status;
        finish(!status || !ready(s_io.drive));
        return;
    }
    /* The card is gone. The next mount clears all its open files. */
    if (!ready(s_io.drive)) { s_io.status = -1; finish(1u); return; }
    if (step < READ && !status && !s_io.given_up && !stop()) {
        if (step == OPEN && s_io.offset) {
            s_io.step = SEEK;
            FS_SEEK(next, s_io.file, s_io.offset, 0u);      /* from the start */
        } else {
            s_io.step = READ;
            FS_READ(next, s_io.file, s_io.len, s_piece);
        }
        return;
    }
    s_io.step = CLOSE;
    FS_CLOSE(next, s_io.file, 0u, 0u);
}
static void found(int32_t status) { s_io.status = status; finish(1u); }

static void begin(uint32_t step) {
    s_io.given_up = 0u; s_io.status = -1; s_io.count = 0u; s_io.opened = -1;
    s_io.step = step; s_io.since = ms();
    s_io.busy = 1u;
    FENCE();
}

static void nap(void) {                                     /* until a message comes, or TURN_MS */
    uint8_t data[16];
    Msg m = { 0, 0, 0, 0, data };
    (void)MSG_RECEIVE(TASK, &m, TURN_MS);
}

/* 1 when stock has answered. After IO_MS the job gives up, but the answer may still come and may still write to
 * our memory. So s_io stays busy, and nothing else is read until it does. */
static uint32_t answered(void) {
    while (s_io.busy) {
        if (ms() - s_io.since > IO_MS) { s_io.given_up = 1u; return 0u; }
        nap();
    }
    FENCE();
    return 1u;
}

/* Wait for the right to use the card. Photos and our other features go first. finish() gives it back. */
static int32_t claim(uint32_t drive) {
    int32_t rc;
    while (!(rc = stop())) {
        if (!ready(drive)) return PRO_HWLUT_SD_ERR_IO;      /* or half of a file could come from another card */
        if (CARD_STUCK) return PRO_HWLUT_SD_ERR_BUSY;
        if (CARD_FREE() && CARD_TAKE()) {
            if (ready(drive)) return 0;
            CARD_GIVE();
            return PRO_HWLUT_SD_ERR_IO;
        }
        nap();
    }
    return rc == PRO_HWLUT_SD_ERR_IO ? PRO_HWLUT_SD_ERR_BUSY : rc;  /* a minute of waiting: nothing is wrong with the card */
}

/* The number of bytes, less than `len` only at the end of the file. */
static int32_t read_piece(uint32_t drive, uint32_t offset, uint32_t len) {
    int32_t rc = claim(drive);
    if (rc) return rc;
    pro_hwlut_dcache_clean_inv_range(s_piece, PIECE, 0);
    s_io.drive = drive; s_io.offset = offset; s_io.len = len;
    begin(OPEN);
    uint32_t file = FS_OPEN(next, s_path, 0u);              /* answers also when it returns 0: no free handle */
    if (!answered() || !file) return PRO_HWLUT_SD_ERR_IO;
    /* Clean too: stock copies the last piece of a file with the CPU, so it is only in the cache. */
    pro_hwlut_dcache_clean_inv_range(s_piece, PIECE, 0);
    if ((rc = stop())) return rc;
    if (s_io.opened == MISSING && !offset) return PRO_HWLUT_SD_ERR_NOT_FOUND;
    if (s_io.opened == FULL) return PRO_HWLUT_SD_ERR_BUSY;
    return s_io.status || s_io.count > len ? PRO_HWLUT_SD_ERR_IO : (int32_t)s_io.count;
}

/* ---- The files ---- */
/* `got`: the size of the first piece, which is there already. */
static int32_t read_text(uint32_t kind, uint32_t got) {
    if (got >= PRO_CARD_TEXT) return PRO_CUBE_ERR_UNSUPPORTED_DIM;
    for (uint32_t i = 0u; i < got; ++i) s_text[kind][i] = (char)s_piece[i];
    s_size[kind] = got;
    return got ? 0 : PRO_CUBE_ERR_TRUNCATED;
}

static int32_t read_cube(uint32_t drive, uint32_t got) {
    uint16_t *spare = s_sd_stage;
    int32_t rc = pro_cube_stream_init(&s_cube, spare);
    for (uint32_t total = got; !rc; total += got) {
        for (uint32_t at = 0u; !rc && at < got; at += SLICE) {
            uint32_t n = got - at;
            if (!(rc = stop())) rc = pro_cube_stream_feed(&s_cube, (const char *)s_piece + at, n < SLICE ? n : SLICE);
        }
        if (rc) return rc;
        if (got < PIECE) {
            if (!total) return PRO_CUBE_ERR_TRUNCATED;
            rc = pro_cube_stream_finish(&s_cube, 0);
            pro_hwlut_dcache_clean_inv_range(spare, sizeof s_lut_a, 0);        /* as for the built-in tables */
            return rc;
        }
        if (total >= PRO_HWLUT_SD_MAX_CUBE_BYTES) return PRO_CUBE_ERR_UNSUPPORTED_DIM;
        int32_t more = read_piece(drive, total, PIECE);
        if (more < 0) return more;
        got = (uint32_t)more;
    }
    return rc;
}

/* The first *.CUB or *.CUBE in LUTS that opens, or the first small *.FLO or *.FLOG in LOG.
 * Stock keeps one search for each card, so another reader may
 * replace ours: every name is checked again. */
static int32_t read_any(uint32_t drive) {
    static char luts[] = "A:\\LUTS", logs[] = "A:\\LOG";
    const uint32_t log = s_job.kind == PRO_CARD_LOG;
    char *dir = log ? logs : luts;
    int32_t rc = PRO_HWLUT_SD_ERR_NOT_FOUND, got;
    dir[0] = (char)drive;
    for (uint32_t i = 0u; i <= PRO_HWLUT_SD_FIND_MAX; ++i) {
        int32_t s = claim(drive);
        if (s) return s;
        for (uint32_t k = 0u; k < sizeof s_entry; ++k) s_entry[k] = 0u;
        s_io.drive = drive;
#if !defined(PRO_CARD_SIM) || defined(GFXP_CAPTURE_WRITER_TEST)
        bb_abort_scan(); /* the wildcard LUT/log lookup takes over the card search cursor */
#endif
        begin(FIND);
        if (!i) FS_FIND_FIRST(drive, found, s_entry, dir, log ? "*.FLO*" : "*.CUB*");
        else FS_FIND_NEXT(drive, found, s_entry);
        if (!answered()) return PRO_HWLUT_SD_ERR_IO;
        if (s_io.status) break;
        if (!(log ? pro_hwlut_flog_entry : pro_hwlut_cube_entry)(s_path, sizeof s_path, (char)drive, s_entry)) continue;
        if ((got = read_piece(drive, 0u, log ? PRO_CARD_TEXT : PIECE)) == PRO_HWLUT_SD_ERR_NOT_FOUND) continue;
        rc = got;
        if (!log || got < PRO_CARD_TEXT) break;             /* a .flog of 1024 values: look for one with a formula */
    }
    return rc;
}

/* Only the exact named request has a short counterpart. USER.CUB,
 * other callers and wildcard searches keep their existing policy. */
static uint32_t named_alias(const Ask *a) {
    if (a->value >= 10u) return 0u; /* RA, FC, W+ and Y25 are exact short names */
    const char *name = pro_named_path(a->value);
    if (!name) return 0u;
    for (uint32_t i = 0u; i < sizeof a->path; ++i) {
        if (a->path[i] != name[i]) return 0u;
        if (!name[i]) return a->value - PRO_NAMED_FIRST + 1u;
    }
    return 0u;
}

static int32_t read_ask(const Ask *a, uint32_t *short_ok) {
    static const char *const user[3] = { "USER.CUB", "USER.CUBE", "USER.CUB" };
    int32_t rc = PRO_HWLUT_SD_ERR_NO_CARD;
    uint32_t drive = 'A';
    for (; drive <= 'B'; ++drive) {
        if (!ready(drive)) continue;
        rc = PRO_HWLUT_SD_ERR_NOT_FOUND;
        for (uint32_t i = 0u; rc == PRO_HWLUT_SD_ERR_NOT_FOUND && i < (a->path[0] ? 1u : s_job.kind == PRO_CARD_LUT ? 3u : 0u); ++i) {
            int32_t s = stop();
            if (s) return s;
            if (a->path[0]) {
                for (uint32_t k = 0u; k < sizeof a->path; ++k) s_path[3u + k] = a->path[k];
                s_path[1] = ':'; s_path[2] = '\\';
            } else if (!pro_hwlut_build_sd_path(s_path, sizeof s_path, user[i], i == 2u)) continue;
            s_path[0] = (char)drive;
            /* Six-look edition, 2026-12-26. A named LUT also needs full pieces.
             * Only a small text request can end at PRO_CARD_TEXT. */
            rc = read_piece(drive, 0u, s_job.kind == PRO_CARD_LUT ? PIECE : PRO_CARD_TEXT);
            if (rc == PRO_HWLUT_SD_ERR_NOT_FOUND && s_job.kind == PRO_CARD_LUT && a->path[0]) {
                uint32_t slot = named_alias(a);
                if (slot) {
                    static const char alias[] = "LUTS\\LOOK00.CUB";
                    _Static_assert(sizeof alias <= PRO_NAMED_PATH, "Alias exceeds request");
                    for (uint32_t k = 0u; k < sizeof alias; ++k) s_path[3u+k] = alias[k];
                    s_path[3u+sizeof("LUTS\\LOOK0")-1u] = (char)('0'+slot);
                    /* Keep this drive and s_path for every subsequent piece. */
                    rc = read_piece(drive, 0u, PIECE);
                    if (rc >= 0) *short_ok = 1u;
                }
            }
        }
        if (rc == PRO_HWLUT_SD_ERR_NOT_FOUND && !a->path[0]) rc = read_any(drive);
        if (rc != PRO_HWLUT_SD_ERR_NOT_FOUND) break;
    }
    if (rc < 0) return rc;
    if (s_job.kind != PRO_CARD_LUT) return read_text(s_job.kind, (uint32_t)rc);
    rc = read_cube(drive, (uint32_t)rc);
    if (!rc && a->path[0] && a->value-10u < 3u && !color_grid_lit(s_sd_stage))
        return PRO_CUBE_ERR_SYNTAX;
    return rc;
}

/* ---- The load-test task ---- */
static uint32_t take(Ask *a) {
    for (uint32_t k = 0u; k < PRO_CARD_KINDS; ++k) {
        Ask *q = &s_ask[k];
        uint32_t seq = q->seq, want = q->want;
        FENCE();
        if (!want || want == q->done || (seq & 1u)) continue;       /* the UI task sends a wake after a change */
        a->value = q->value;
        for (uint32_t i = 0u; i < sizeof a->path; ++i) a->path[i] = q->path[i];
        FENCE();
        if (q->seq != seq) continue;
        s_job.kind = k; s_job.want = want; s_job.since = ms();
        return 1u;
    }
    return 0u;
}

static uint32_t reason(int32_t rc);
static void work(void) {
    static Ask a;                                           /* not on the 3 KB stack */
    while (take(&a)) {
        Ask *q = &s_ask[s_job.kind];
        if (s_job.kind==PRO_CARD_LUT) dx_state(DX_IO,7u);
        if (s_job.kind == PRO_CARD_LUT)
            __atomic_store_n(&s_cube_writing, 1u, __ATOMIC_SEQ_CST);
        int32_t rc = s_io.busy ? PRO_HWLUT_SD_ERR_BUSY : stop();
        uint32_t short_ok = 0u;
        if (!rc) rc = read_ask(&a, &short_ok);
        if (s_job.kind == PRO_CARD_LUT)
            __atomic_store_n(&s_cube_writing, 0u, __ATOMIC_RELEASE);
        if (!rc) rc = stop();
        if (rc == OTHER) continue;                          /* the newer request is next */
        if (s_job.kind==PRO_CARD_LUT) {
            unsigned code=rc ? reason(rc) : 0u;
            dx_state(DX_LUT,(!rc && short_ok) ? 8u : code);
            if (code && code<PRO_CARD_BUSY) dx_first(DX_FIRST,code);
            if (!code) dx_state(DX_IO,0u);
        }
        q->rc = rc;
        FENCE();
        q->done = s_job.want;
        FENCE();
        s_due = 1u;                                         /* nobody is called or waited for: see pro_card_apply */
    }
}

#include "gfxp_capture_writer.inc"
#include "gfxp_blackbox_writer.inc"
/* SPDX-License-Identifier: GPL-2.0-only
 * Same bounded pieces and card ownership rules as a named LUT. */
#if defined(__arm__) && !defined(PRO_CARD_SIM)
extern uint32_t gfxp_wall_accept(const uint8_t *, uint32_t);
extern uint8_t *gfxp_wall_staging(void);
/* SPDX-License-Identifier: GPL-2.0-only
 * Nonblocking delivery to the stock dotlcd task. Same Msg ABI as wake().
 * Queue 158, draw message 0x18f9, command 7 (refresh), flag 0, no callback.
 * Do not issue command 6 here: it fills the stock surface. */
#include "pro_hw_diag_log.h"
void gfxp_wall_note(uint32_t stage, uint32_t value)
{
    const GfxpBlackboxEvent e = {TICKS, GFXP_BB_WALL, stage, value};
    (void)gfxp_blackbox_enqueue(&e);
}

__attribute__((used,retain,noinline)) uint32_t gfxp_wall_request(void)
{
    uint32_t data[38];
    for (unsigned i = 0; i < 38u; ++i) data[i] = 0u;
    data[1] = 7u;
    typedef uint32_t (*current_task_t)(void);
    uint8_t sender = (uint8_t)((current_task_t)(uintptr_t)0x012B6094u)();
    Msg m = {0x18f9u, sender, 158u, sizeof(data), data};
    return MSG_SEND(158u, &m) != 0;
}

static void wall_refresh(void)
{
    if (!__atomic_load_n(&gfxp_bb_final, __ATOMIC_ACQUIRE))
        gfxp_wall_note(3u, gfxp_wall_request());
}

static void wall_kick(void);
void gfxp_wall_changed(unsigned mode)
{
    extern void gfxp_wall_resume(void);
    gfxp_wall_resume();
    wall_kick();
    gfxp_wall_note(2u, mode);
    wall_refresh();
}

extern unsigned gfxp_panel_mode(void);

/* SPDX-License-Identifier: GPL-2.0-only
 * No recurring card reads for animation and no new worker. Optional config
 * is read once on first use of either custom dashboard or a date stamp. */
extern unsigned gfxp_lab_get(unsigned);
extern unsigned gfxp_wall_is_anim(void);
extern unsigned gfxp_wall_has(unsigned slot);
extern uint32_t gfxp_wall_parts(const uint8_t *, uint32_t, const uint8_t *, uint32_t, unsigned);
enum { WALL_TOTAL = 8 + 38*230, WALL_HEAD = 640 };
_Static_assert(WALL_TOTAL-WALL_HEAD < PIECE, "wall size must leave a trailing-byte check");
__attribute__((section(".pro_late_state"),aligned(8))) static uint8_t wall_head[WALL_HEAD];
static uint32_t wall_done, wall_start, wall_attempts, wall_index, wall_code, wall_cfg, wall_cfg_retry;
static uint32_t wall_designs[2], wall_date;
static uint32_t wall_last, wall_posted, wall_queued;

/* Both loggers may have stopped and the worker can already be waiting
 * indefinitely. Merge edits until the worker resamples the current values.
 * Do not change the display ack or any file/shot gates from the menu. */
static void wall_kick(void)
{
    if (!__atomic_load_n(&gfxp_bb_final, __ATOMIC_ACQUIRE) &&
        !__atomic_exchange_n(&wall_queued, 1u, __ATOMIC_RELEASE) && wake())
        __atomic_store_n(&wall_queued, 0u, __ATOMIC_RELEASE);
}

void gfxp_wall_date_start(void)
{
    if (!__atomic_load_n(&wall_cfg, __ATOMIC_ACQUIRE)) wall_kick();
}

void gfxp_wall_ack(void)
{
    __atomic_store_n(&wall_posted, 0u, __ATOMIC_RELEASE);
}
unsigned gfxp_wall_design(unsigned n)
{
    unsigned value = __atomic_load_n(&wall_designs[n&1u], __ATOMIC_ACQUIRE);
    return value ? value : n ? 0xff12u : 0x6b01u;
}
unsigned gfxp_wall_date(void)
{
    return __atomic_load_n(&wall_date, __ATOMIC_ACQUIRE);
}
unsigned gfxp_wall_date_ready(void)
{
    unsigned state=__atomic_load_n(&wall_cfg,__ATOMIC_ACQUIRE);
    return state==1u || state==2u;
}
unsigned gfxp_wall_status(void)
{
    unsigned slot = gfxp_lab_get(0u);
    if (gfxp_wall_has(slot)) return 1u;
    unsigned state = __atomic_load_n(&wall_code, __ATOMIC_ACQUIRE);
    return (state >> 8) == slot ? state&255u : 0u;
}
extern void gfxp_boot26(uint32_t);
/* Date is independent of the wallpaper. OFF never preloads the 8748-byte
 * library. At any later menu change the original wake path remains active. */
static unsigned want_wall26(void) {
    return gfxp_panel_mode() && (!wall_done || wall_index != gfxp_lab_get(0u));
}
static uint32_t wall_pending(void)
{
    if (__atomic_load_n(&gfxp_bb_final, __ATOMIC_ACQUIRE)) return 0u;
    return want_wall26() || (!wall_cfg &&
           ((gfxp_panel_mode() && gfxp_lab_get(2u)>=3u) || gfxp_lab_get(3u)));
}
static unsigned wall_period(void)
{
    if (!gfxp_panel_mode() || !gfxp_wall_has(gfxp_lab_get(0u)) ||
        __atomic_load_n(&gfxp_bb_final, __ATOMIC_ACQUIRE)) return 0u;
    unsigned m = gfxp_lab_get(1u);
    unsigned timer = gfxp_lab_get(2u) ? 1000u : 0u;
    if (m>=4u) return 500u;
    if (!m || !gfxp_wall_is_anim()) return timer;
    return m==3u ? 500u : m==1u && !timer ? 2000u : 1000u;
}
static void wall_clock(void)
{
    uint32_t period = wall_period();
    if (!period) return;
    uint32_t age = ms()-wall_last;
    if (age < period || (age<5000u && __atomic_load_n(&wall_posted, __ATOMIC_ACQUIRE)) ||
        !allowed() || RD8(0x03381591u) || s_io.busy || s_capture_log.op || s_blackbox.op) return;
    wall_last = ms();
    __atomic_store_n(&wall_posted, 1u, __ATOMIC_RELEASE);
    if (gfxp_wall_request()) gfxp_wall_ack();
}

static unsigned wall_config(const uint8_t *data)
{
    static const char magic[] = "GFX23CF1";
    for (unsigned i=0; i<8; ++i) if (data[i] != magic[i]) return 4u;
    for (unsigned i=8; i<16; i+=4)
        if (data[i]<1u || data[i]>2u || data[i+1u]>2u || !data[i+2u] || data[i+3u]) return 4u;
    unsigned d = data[20] | (data[21]<<8) | (data[22]<<16) | ((unsigned)data[23]<<24);
    if (data[16]>1u || data[17] || data[18] || data[19] ||
        (data[16] ? d<20000101u || d>20991231u : !!d)) return 4u;
    for (unsigned i=0; i<2u; ++i) {
        const uint8_t *q = data+8u+4u*i;
        __atomic_store_n(wall_designs+i, q[0]|(q[1]<<4)|(q[2]<<8), __ATOMIC_RELEASE);
    }
    __atomic_store_n(&wall_date,d,__ATOMIC_RELEASE);
    return 1u;
}

static unsigned wall_error(int32_t got)
{
    return got == PRO_HWLUT_SD_ERR_NOT_FOUND ? 2u :
           got == PRO_HWLUT_SD_ERR_BUSY || !allowed() ? 6u : got < 0 ? 5u : 3u;
}

static unsigned wall_read(unsigned slot)
{
    static const char primary[] = "A:\\GFXWALL.BIN";
    for (unsigned i=0; i<sizeof(primary); ++i) s_path[i] = primary[i];
    if (slot) {
        if (slot>=15u) return 4u;
        s_path[7]=(char)('0'+(slot+1u)/10u);
        s_path[8]=(char)('0'+(slot+1u)%10u);
        for (unsigned i=9u; i<sizeof(primary)-1u; ++i) s_path[i]=primary[i+1u];
    }
    /* Keep the original first-load two-piece transport so the primary
     * wallpaper also works with earlier builds. No live frame exists yet. */
    uint8_t *dst = !slot ? gfxp_wall_staging() : 0;
    unsigned head = dst ? PIECE : WALL_HEAD;
    int32_t got = read_piece('A',0u,head);
    if (got != (int32_t)head) return wall_error(got);
    if (!dst) dst = wall_head;
    for (unsigned i=0; i<head; i++) dst[i]=s_piece[i];
    if (!UI_FREE() || !allowed() || !CARD_FREE() || !log_places() || slot!=gfxp_lab_get(0u)) return 6u;
    got = read_piece('A',head,PIECE);
    if (got != (int32_t)(WALL_TOTAL-head)) return wall_error(got);
    if (slot!=gfxp_lab_get(0u) || !allowed()) return 6u;
    unsigned accepted = gfxp_wall_parts(dst, head, (const uint8_t *)s_piece, WALL_TOTAL-head, slot);
    return accepted==1u ? 1u : accepted==2u ? 6u : 4u;
}

static void wall_poll(void)
{
    (void)__atomic_exchange_n(&wall_queued, 0u, __ATOMIC_ACQUIRE);
    if (wall_resume_code && !s_blackbox.op && allowed() &&
        gfxp_wall_restore(wall_resume_code)) {
        wall_resume_code=0u;
        if (gfxp_panel_mode() && gfxp_wall_has(gfxp_lab_get(0u))) wall_refresh();
    }
    wall_clock();
    if (!wall_pending()) return;
    unsigned slot = gfxp_lab_get(0u);
    if (want_wall26() && wall_index != slot) {
        wall_index = slot; wall_attempts = 0u; wall_start = ms()|1u;
        wall_done = gfxp_wall_has(slot);
        __atomic_store_n(&wall_code,slot<<8,__ATOMIC_RELEASE);
        if (wall_done) wall_refresh();
        return;
    }
    unsigned config = !want_wall26();
    if (!wall_start) { wall_start = ms()|1u; return; }
    uint32_t age = ms() - (wall_start & ~1u);
    if (age < (slot || config ? 200u : 1000u) || s_io.busy || CARD_STUCK || s_capture_log.op ||
        s_blackbox.op || !allowed() || RD8(0x03381591u) ||
        !UI_FREE() || !CARD_FREE() || !log_places() || !ready('A')) return;
    for (unsigned i=0; i<PRO_CARD_KINDS; ++i)
        if (s_ask[i].want && s_ask[i].want != s_ask[i].done) return;
    s_job.since = ms();
    wall_reading = 1u;
    unsigned result;
    if (config) {
        static const char cfg[] = "A:\\GFXCFG.BIN";
        for (unsigned i=0; i<sizeof(cfg); ++i) s_path[i] = cfg[i];
        int32_t got = read_piece('A', 0u, PIECE);
        result = got==24 ? wall_config((const uint8_t *)s_piece) : wall_error(got);
    } else {
        gfxp_boot26(4u);
        result = wall_read(slot);
        gfxp_boot26(5u);
    }
    wall_reading = 0u;
    wall_start = ms()|1u;
    if (slot!=gfxp_lab_get(0u)) return;
    if (config) {
        if (result==6u && !s_io.busy && ++wall_cfg_retry<3u) return;
        __atomic_store_n(&wall_cfg,result,__ATOMIC_RELEASE);
        gfxp_wall_note(6u,result);
    } else {
        if (result==6u && !s_io.busy && ++wall_attempts<3u) return;
        wall_done = 1u;
        __atomic_store_n(&wall_code, (slot<<8)|result, __ATOMIC_RELEASE);
        gfxp_wall_note(1u,result);

    }
    if (result==1u && gfxp_panel_mode()) wall_refresh();
}

#endif


uint32_t gfx_pro_card_receive(uint32_t queue, void *msg, uint32_t wait) {
    dx_hit(DX_WORKER);
#if defined(__arm__) && !defined(PRO_CARD_SIM)
    gfxp_boot26(1u);
#endif
    gfxp_bb_work();                                                 /* first: a request may be older than this hook */
    wait = gfxp_bb_wait(wait);
#if defined(__arm__) && !defined(PRO_CARD_SIM)
    wall_poll();
    if ((wall_resume_code || wall_pending() || wall_period()) && wait > 500u) wait = 500u;
#endif
    uint32_t rc = (uint32_t)MSG_RECEIVE(queue, msg, wait);
    /* Ours: not 0, so stock's loop comes back here at once, through the code that is active then. */
    if (rc || ((const Msg *)msg)->id != WAKE) return rc;
    /* Also drain the request that woke an already sleeping receive. */
    gfxp_bb_work();
    return 1u;
}

/* ---- The UI task ---- */
#if defined(__arm__)
uint32_t gfxp_level_position(void) { return where(); }

uint32_t gfxp_strength_get(void) {
    return (uint32_t)(__atomic_load_n(&s_strength_delta, __ATOMIC_ACQUIRE) + 2);
}

uint32_t gfxp_dehaze_get(void) {
    return __atomic_load_n(&s_dehaze, __ATOMIC_ACQUIRE);
}

uint32_t gfxp_strength_ready(void) {
    uint32_t choice = gfxp_diag_look(0u);
    if (!choice || choice == 100u || gfx_pro_hwlut_has_user_cube() ||
        !gfx_pro_hwlut_card_lut() || __atomic_load_n(&s_using, __ATOMIC_ACQUIRE)) return 0u;
    uint32_t ram = __atomic_load_n(&s_ram_slot, __ATOMIC_ACQUIRE);
    if (ram) return ram == choice;
    if (s_ask[PRO_CARD_LUT].want || gfxp_diag_look(1u) != choice) return 0u;
    /* Cancellation clears want before this fence. A worker already inside
     * the parser owns the stage until it leaves, even after cancellation. */
    FENCE();
    return !__atomic_load_n(&s_cube_writing, __ATOMIC_ACQUIRE);
}

uint32_t gfxp_strength_store(uint32_t v) {
    if (v > 16u || v == (v < 5u ? gfxp_strength_get() : gfxp_dehaze_get()+5u) ||
        !gfxp_strength_ready() ||
        !allowed() || !UI_FREE()) return 0u;
    if (s_saved_master) {
        const uint16_t *backup = spare_lut();
        for (uint32_t n = 0; n < LUT_WORDS; ++n) s_sd_stage[n] = backup[n];
    }
    int32_t delta = v < 5u ? (int32_t)v - 2 : s_strength_delta;
    uint32_t haze = v < 5u ? s_dehaze : v - 5u;
    render_lut(gfxp_diag_look(0u), s_ram_slot != 0u, delta, haze);
    __atomic_store_n(&s_dehaze, (uint8_t)haze, __ATOMIC_RELEASE);
    __atomic_store_n(&s_strength_delta, delta, __ATOMIC_RELEASE);
    return 1u;
}
#endif

/* A cursor step already asked for this table. An explicit confirmation of
 * that same step may keep its one read. Failed, stale and deliberate reloads
 * take the normal path. Application still needs the normal UI safety checks. */
#if defined(__arm__)
uint32_t gfxp_lut_keep(uint32_t request, uint32_t group, uint32_t value) {
    const Ask *q = &s_ask[PRO_CARD_LUT];
    if (!request || s_using || request != q->want || request == s_ram_request ||
        q->group != group || q->value != value || q->where != where() ||
        ms() - q->asked > LOST_MS) return 0u;
    if (__atomic_load_n(&q->done, __ATOMIC_ACQUIRE) == request) {
        if (q->rc) return 0u;
        s_due = 1u;
    }
    return 1u;
}
#endif

static uint32_t reason(int32_t rc) {
    switch (rc) {
    case PRO_HWLUT_SD_ERR_NO_CARD:      return PRO_CARD_NO_CARD;
    case PRO_HWLUT_SD_ERR_NOT_FOUND:    return PRO_CARD_NO_FILE;
    case PRO_CUBE_ERR_UNSUPPORTED_DIM:  return PRO_CARD_BAD_SIZE;
    case PRO_CUBE_ERR_ARG:
    case PRO_CUBE_ERR_SYNTAX:
    case PRO_CUBE_ERR_OVERFLOW:         return PRO_CARD_BAD_FILE;
    case PRO_CUBE_ERR_TRUNCATED:        return PRO_CARD_CUT_OFF;
    case PRO_HWLUT_SD_ERR_IO:           return PRO_CARD_IO_ERROR;
    default:                            return PRO_CARD_BUSY;
    }
}

uint32_t pro_card_use(uint32_t kind, uint32_t group, uint32_t value, const char *path) {
    Ask *q = &s_ask[kind];
    if (s_using == kind + 1u) {
        if (kind == PRO_CARD_LUT) {
            if (q->group != group || q->value != value) return 0u;
            publish_lut(group, value);
        }
        return 1u;
    }
    if (kind == PRO_CARD_LUT) preserve_master();
    q->want = 0u;
    q->seq++;
    FENCE();
    q->group = group; q->value = value; q->asked = ms(); q->where = where();
    uint32_t i = 0u;
    for (; path && path[i] && i + 1u < sizeof q->path; ++i) q->path[i] = path[i];
    for (; i < sizeof q->path; ++i) q->path[i] = 0;
    s_reason[kind] = PRO_CARD_NONE;
    if (!++s_number) ++s_number;
    FENCE();
    q->seq++;
    q->want = q->last = s_number;
    FENCE();
    wake();
    return 0u;
}

const char *pro_card_text(uint32_t kind, uint32_t *len) {
    *len = s_size[kind];
    return s_text[kind];
}

void pro_card_bad(uint32_t kind) { s_reason[kind] = PRO_CARD_BAD_FILE; }

void pro_card_drop(uint32_t kind) {
    if (s_using) return;                                    /* this is the choice itself */
    s_ask[kind].want = 0u;
    s_reason[kind] = PRO_CARD_NONE;
}

void pro_card_asked(uint32_t *number) { for (uint32_t k = 0u; k < PRO_CARD_KINDS; ++k) number[k] = s_ask[k].want; }

/* The files asked for since then no longer count, and those that were on their way still do. */
void pro_card_back(const uint32_t *number) {
    for (uint32_t k = 0u; k < PRO_CARD_KINDS; ++k) {
        Ask *q = &s_ask[k];
        if (q->want == number[k]) continue;
        if (k == PRO_CARD_LUT && number[k] && number[k] == s_saved_lut.want && q->last != number[k]) {
            if (where() != s_saved_lut.position) {
                q->want = 0u;
                s_reason[k] = PRO_CARD_BUSY;
                continue;
            }
            pro_card_use(k, s_saved_lut.group, s_saved_lut.value, pro_named_path(s_saved_lut.value));
            if (s_ram_request == number[k]) s_ram_request = q->want;
            continue;
        }
        s_reason[k] = PRO_CARD_NONE;
        q->want = q->last == number[k] ? number[k] : 0u;    /* the request and what was read for it are still there */
        FENCE();
        if (q->want) { s_due = 1u; wake(); }
    }
}
uint32_t pro_card_applying(void) { return s_using; }
uint32_t pro_card_recent(uint32_t kind) { return ms() - s_ask[kind].asked < NEWS_MS; }

uint32_t pro_card_row(uint32_t kind) {
    Ask *q = &s_ask[kind];
    if (!q->want) return s_reason[kind];
    if (q->done == q->want) {
        FENCE();
        int32_t rc = q->rc;
        return rc ? reason(rc) : PRO_CARD_LOADING;          /* read, and in use as soon as the UI task may */
    }
    if (ms() - q->asked <= LOST_MS) return PRO_CARD_LOADING;
    q->want = 0u;                                           /* once the row says no, it stays no */
    return s_reason[kind] = PRO_CARD_BUSY;
}

uint32_t pro_card_due(void) {
    const Ask *q = &s_ask[PRO_CARD_LUT];
    return s_due || (q->want && q->want != s_ram_request && k_ram_candidate(PRO_CARD_LUT, q));
}

static void publish_pending_ram(Ask *q) {
    s_ram_request = q->want;
    s_use_ram = 1u;
    s_using = PRO_CARD_LUT + 1u;
    UI_COMMIT(q->group, q->value);
    s_using = 0u;
    s_use_ram = 0u;
}

/* After list exit, allow a RAM preview on the first safe menu UI turn.
 * Leave completed reads, all SD publication and unrelated jobs on their
 * original path. Same-slot reloads retain the current user's table. */
#if defined(__arm__)
void gfxp_lut_early(void) {
    Ask *q = &s_ask[PRO_CARD_LUT];
    if (s_using || !q->want || q->want == s_ram_request || q->done == q->want ||
        q->group != PRO_DGRP_BASE + PRO_MENU_CUSTOM_3D_LUT ||
        !k_ram_candidate(PRO_CARD_LUT, q) || q->where != where() ||
        !allowed() || !UI_FREE()) return;
    publish_pending_ram(q);
}
#endif

/* The UI task, when stock asks for a menu value. A choice in the film lists waits until the menu is closed: stock stores a
 * film of its own with it. Nothing is taken into a photo or a clip, or on the way to Playback or power-off: it waits. */
void pro_card_apply(uint32_t closed) {
    uint32_t left = 0u;
    if (s_using) return;
    s_due = 0u;                                             /* first: the loader may set it again at any time */
    FENCE();
    for (uint32_t k = 0u; k < PRO_CARD_KINDS; ++k) {
        Ask *q = &s_ask[k];
        if (!q->want) continue;
        const uint32_t answered_lut = q->done == q->want;
        if (answered_lut) FENCE();
        const int32_t answer = answered_lut ? q->rc : 0;
        if (k == PRO_CARD_LUT && answered_lut) gfxp_bb_result();
        /* UI owns publication. A missing named file can arrive before
         * the first idle UI turn. Use the same existing RAM eligibility
         * as on a slow read; never use the staging buffer on error. */
        if (!answered_lut || (k == PRO_CARD_LUT && answer == PRO_HWLUT_SD_ERR_NOT_FOUND)) {
            if (k_ram_candidate(k, q) && q->want != s_ram_request) {
                if (!allowed() || !UI_FREE()) { left = 1u; continue; }
                if (q->where != where()) {
                    q->want = 0u;
                    s_reason[k] = PRO_CARD_BUSY;
                    continue;
                }
                publish_pending_ram(q);
            }
            if (!answered_lut) continue;
        }
        int32_t rc = answer;
        uint32_t film = q->group == FILM || q->group == MOVIE_FILM;
        if (!rc && ((film && !closed) || !allowed() || !UI_FREE())) { left = 1u; continue; }
        if (!rc && q->where != where()) rc = PRO_HWLUT_SD_ERR_BUSY;             /* the dial or the movie switch was turned */
        q->want = 0u;
        s_reason[k] = rc ? (uint8_t)reason(rc) : PRO_CARD_NONE;
        if (rc) continue;
        s_using = (uint8_t)(k + 1u);
        UI_COMMIT(q->group, q->value);
        s_using = 0u;
        if (film) UI_TAKE_ALL(0u);                          /* stock's menu does this itself */
    }
    if (left) s_due = 1u;
}
#else                                   /* no card reader in this build */
const uint32_t g_pro_card_reader = 0u;
void gfxp_preserve_lut(void) {}
uint32_t gfxp_ram_slot(void) { return 0u; }
uint32_t gfxp_ram_request_slot(void) { return 0u; }
uint32_t pro_card_use(uint32_t kind, uint32_t group, uint32_t value, const char *path) {
    (void)kind; (void)group; (void)value; (void)path;
    return 0u;
}
const char *pro_card_text(uint32_t kind, uint32_t *len) { (void)kind; *len = 0u; return ""; }
void pro_card_bad(uint32_t kind) { (void)kind; }
void pro_card_drop(uint32_t kind) { (void)kind; }
void pro_card_asked(uint32_t *number) { (void)number; }
void pro_card_back(const uint32_t *number) { (void)number; }
uint32_t pro_card_applying(void) { return 0u; }
uint32_t pro_card_recent(uint32_t kind) { (void)kind; return 0u; }
uint32_t pro_card_row(uint32_t kind) { (void)kind; return 0u; }
uint32_t pro_card_due(void) { return 0u; }
void pro_card_apply(uint32_t menu_closed) { (void)menu_closed; }
/* The call table names it in every build. Without the hook nobody calls it, and it is stock's own receive. */
uint32_t gfx_pro_card_receive(uint32_t queue, void *msg, uint32_t wait) {
    return ((uint32_t (*)(uint32_t, void *, uint32_t))0x012B6EE8u)(queue, msg, wait);
}
#endif
