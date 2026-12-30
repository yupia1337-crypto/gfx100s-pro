#define LOG_FS_SLOT_MAP_ADDR 0x019D6F9Cu
#define LOG_FS_VTABLE_TBL_ADDR 0x019D7270u
#define LOG_FS_DRIVER_OPEN 0x64u
#define LOG_FW_FS_WRITE 0x012B3258u
#define LOG_FS_MODE_CREATE_WRITE 3u
/* SPDX-License-Identifier: GPL-2.0-only
 * 0.08.00 experimental opt-in camera package. Included after work() in
 * pro_card_load.c. The only producer action outside RAM is a nonwaiting wake
 * of the existing card loader. No UI/shutter/task callback opens a file.
 */
#include "gfxp_capture_event.h"
#include "pro_named_lut.h"
#if defined(PRO_CARD_SIM) && !defined(GFXP_CAPTURE_WRITER_TEST)
/* Keep upstream reader-only host fixtures independent of the new driver. */
#define gfxp_log_work work
#define gfxp_log_wait(wait) (wait)
#else
/* At most 8 MiB of generated CSV data across the reserved directory.
 * The filesystem may allocate one larger cluster per small file. */
enum { LOG_CAP = 32, LOG_BATCH = 8, LOG_LIMIT = 8192, LOG_PROBES = 32, LOG_BYTES = 4096,
       LOG_FILE_BYTES = 1024,
       LOG_IO_MS = 2000, LOG_IDLE_MS = 2000, LOG_BUSY_MS = 30000, LOG_COOL_MS = 1000 };
enum { LOG_MARK, LOG_PROBE, LOG_CONFIRM, LOG_CREATE, LOG_VERIFY };
enum { LOG_IDLE, LOG_OPEN, LOG_READ, LOG_WRITE, LOG_CLOSE };
enum { LOG_OK, LOG_DISABLED, LOG_OFFLINE, LOG_MARKER, LOG_CHECK, LOG_EXHAUSTED,
       LOG_NEW, LOG_OUTPUT, LOG_UNCLOSED, LOG_SHORT, LOG_TIMEOUT, LOG_BUSY, LOG_FAULT };

static const char log_enable[] = "GFXPRO-CAPTURE-0.08.00\n";
static const char log_marker[] = GFXP_LOG_ROOT "ENABLE.TXT";
static const char log_columns[] =
    "version,origin,sequence,dropped,tick10,folder,number,kind,route,lut,lut_source,film,touch,hdf,filename,write_lost\r\n";
_Static_assert(sizeof log_columns-1u+LOG_BATCH*(sizeof(
    "0.08.00,CAMERA,4294967295,4294967295,4294967295,999,9999,RAF,RAF_A_JPG_B,12,SD,37,2,3,DSCF9999.RAF,4294967295\r\n")-1u)
    <=LOG_FILE_BYTES && LOG_FILE_BYTES<LOG_BYTES, "Capture log record exceeds file budget");
#ifdef GFXP_CAPTURE_WRITER_TEST
#define LOG_ORIGIN "SIM"
#else
#define LOG_ORIGIN "CAMERA"
#endif

/* Kept separate from the reader's s_io and s_piece, including on a late answer. */
PRO_ROOM_BSS static char log_payload[2048];
PRO_ROOM_BSS static char log_readback[LOG_BYTES];
static GfxpCaptureEvent log_queue[LOG_CAP];
static struct {
    uint32_t head, tail, producer, last_seq, retired;
    uint32_t batch, used, number, active, op, since, since_busy, waiting;
    uint32_t driver, slot, fh, error, consecutive, cool, failed_at;
    uint32_t cursor, lo, hi, probes, linear;
    char name[sizeof(GFXP_LOG_ROOT "GP000001.CSV")];
    uint32_t answered, answered_ms, aux;
    int32_t status;
} s_capture_log;
#define CL s_capture_log
/* Observable counters, not a success signal to the shooting task. */
volatile uint32_t gfxp_capture_written, gfxp_capture_write_lost, gfxp_capture_write_error;
#define CL_GET(v) __atomic_load_n(&(v),__ATOMIC_ACQUIRE)
#define CL_PUT(v,n) __atomic_store_n(&(v),(n),__ATOMIC_RELEASE)
#define CL_CLOSED 0x80000000u

/* A competing producer loses this observation rather than waiting. The
 * consumer only reads published entries. It does not share a lock with I/O. */
__attribute__((used,noinline))
uint32_t gfxp_capture_enqueue(const GfxpCaptureEvent *e) {
    if (!e || !e->seq || (e->kind != GFXP_CAPTURE_JPG && e->kind != GFXP_CAPTURE_RAF) ||
        CL_GET(CL.retired)) return 0u;
    uint32_t idle = 0;
    if (!__atomic_compare_exchange_n(&CL.producer,&idle,1u,1,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) return 0u;
    uint32_t head = CL_GET(CL.head);
    if ((head & CL_CLOSED) || head - CL_GET(CL.tail) >= LOG_CAP ||
        (CL.last_seq && (int32_t)(e->seq-CL.last_seq) <= 0)) {
        CL_PUT(CL.producer,0u);
        return 0u;
    }
    volatile GfxpCaptureEvent *dst = &log_queue[head % LOG_CAP];
    dst->seq=e->seq; dst->tick10=e->tick10; dst->folder=e->folder; dst->number=e->number;
    dst->kind=e->kind; dst->route=e->route; dst->lut=e->lut; dst->lut_source=e->lut_source;
    dst->film=e->film; dst->touch=e->touch; dst->hdf=e->hdf; dst->dropped=e->dropped;
    for (uint32_t i=0; i<sizeof dst->filename; ++i) dst->filename[i]=e->filename[i];
    /* Publish and stop share one word. If the card failed during the copy,
     * an event is either counted by the consumer or refused to the caller. */
    if (!__atomic_compare_exchange_n(&CL.head,&head,head+1u,1,__ATOMIC_RELEASE,__ATOMIC_RELAXED)) {
        CL_PUT(CL.producer,0u);
        return 0u;
    }
    CL.last_seq=e->seq;
    dx_hit(DX_ACCEPTED);
    CL_PUT(CL.producer,0u);
    wake();
    return 1u;
}

static void log_ch(char c) {
    if (CL.used < sizeof log_payload) log_payload[CL.used++]=c;
}
static void log_txt(const char *s) { while (*s) log_ch(*s++); }
static void log_num(uint32_t n) {
    char decimal_text[10];
    uint32_t i=0;
    do { decimal_text[i++]=(char)('0'+n%10u); n/=10u; } while (n);
    while (i) log_ch(decimal_text[--i]);
}
static uint32_t log_dcf(uint32_t n) { return n>=1u && n<=9999u; }
static uint32_t log_basename(const GfxpCaptureEvent *e) {
    /* Camera defaults only. Never copy a path, arbitrary prefix, or formula. */
    const char *p=e->filename, *ext=e->kind==GFXP_CAPTURE_JPG ? "JPG" : "RAF";
    if (!log_dcf(e->number) || p[12] || p[8]!='.') return 0u;
    static const char dcf[2][4] __attribute__((aligned(4))) = {"DSCF","_DSF"};
    uint32_t ds=1u, adobe=1u, n=e->number;
    for (uint32_t i=0;i<4;++i) {
        ds &= p[i]==dcf[0][i];
        adobe &= p[i]==dcf[1][i];
        if (p[7-i] != (char)('0'+n%10u)) return 0u;
        n/=10u;
    }
    for (uint32_t i=0;i<3;++i) if (p[9+i]!=ext[i]) return 0u;
    return ds|adobe;
}
static void log_csv(const GfxpCaptureEvent *e) {
    log_txt("0.08.00," LOG_ORIGIN ",");
    log_num(e->seq); log_ch(','); log_num(e->dropped); log_ch(','); log_num(e->tick10);
    log_ch(','); if (e->folder>=100u && e->folder<=999u) log_num(e->folder);
    log_ch(','); if (log_dcf(e->number)) log_num(e->number);
    log_txt(e->kind==GFXP_CAPTURE_JPG ? ",JPG," : ",RAF,");
    if (e->route<4u) log_txt(e->route==0u?"A":e->route==1u?"B":e->route==2u?"AB":"RAF_A_JPG_B");
    log_ch(',');
    uint32_t known=e->lut<=2u || pro_named_slot(e->lut);
    if (known) log_num(pro_named_wire(e->lut));
    log_ch(',');
    if (!e->lut && e->lut_source==GFXP_CAPTURE_LUT_OFF) log_txt("OFF");
    if (known && e->lut && e->lut_source==GFXP_CAPTURE_LUT_SD) log_txt("SD");
    if (e->lut>=4u && e->lut<=8u && e->lut_source==GFXP_CAPTURE_LUT_RAM) log_txt("RAM");
    log_ch(','); if (!e->film || (e->film>=32u && e->film<=37u)) log_num(e->film);
    log_ch(','); if (e->touch<=2u) log_num(e->touch);
    log_ch(','); if (e->hdf<=3u) log_num(e->hdf);
    log_ch(','); if (log_basename(e)) log_txt(e->filename);
    log_ch(','); log_num(gfxp_capture_write_lost); log_txt("\r\n");
}
static void log_prepare(uint32_t count) {
    CL.batch = count<LOG_BATCH ? count : LOG_BATCH;
    CL.used=CL.probes=0u;
    log_txt(log_columns);
    for (uint32_t i=0;i<CL.batch;++i) log_csv(&log_queue[(CL.tail+i)%LOG_CAP]);
    CL.active=LOG_MARK;
}
static void log_name(void) {
    static const char pattern[]=GFXP_LOG_ROOT "GP000001.CSV";
    for (uint32_t i=0;i<sizeof pattern;++i) CL.name[i]=pattern[i];
    uint32_t n=CL.number;
    for (uint32_t j=0;j<6;++j) { CL.name[17u-j]=(char)('0'+n%10u); n/=10u; }
}
/* Probe only one name per turn. For a contiguous directory use doubling
 * and then bisection. Holes need not be sorted: both search and commit must
 * see an explicit MISSING on the chosen name. If the high end is occupied
 * too, spend the remaining small probe budget on nearby holes. */
static uint32_t log_probe(void) {
    if (CL.cursor>=LOG_LIMIT || CL.probes>=LOG_PROBES) return 0u;
    ++CL.probes;
    if (CL.hi) {
        CL.number=CL.lo+(CL.hi-CL.lo)/2u;
        if (CL.hi==CL.lo+1u) {
            CL.number=CL.hi;
            CL.active=LOG_CONFIRM;
        }
    } else if (CL.linear || CL.lo>=LOG_LIMIT) {
        if (!CL.linear) { CL.linear=1u; CL.lo=CL.cursor; }
        if (CL.lo>=LOG_LIMIT) return 0u;
        CL.number=CL.lo+1u;
    } else {
        uint32_t step=CL.lo-CL.cursor;
        CL.number=CL.lo+(step?step:1u);
        if (CL.number>LOG_LIMIT) CL.number=LOG_LIMIT;
    }
    log_name();
    return 1u;
}

/* Same guard as pro_subject.c places_free() on drive A, plus the stock
 * screenshot mapping check. These are the public GFX100S 2.13 definitions. */
static uint32_t log_drive(void) {
    if (!ready('A')) return 0u;
    uint32_t slot=RD32(LOG_FS_SLOT_MAP_ADDR);
    if (slot>=2u) { dx_state(DX_DRIVE,2u); return dx_busy(5u); }
    uint32_t driver=RD32(LOG_FS_VTABLE_TBL_ADDR+4u*slot);
    if (!driver || (driver&3u) || (CL.driver && (CL.slot!=slot || CL.driver!=driver))) { dx_state(DX_DRIVE,3u); return dx_busy(5u); }
    CL.slot=slot; CL.driver=driver;
    return 1u;
}
static uint32_t log_quiet(void) {
    if (RD8(0x03381591u)) return dx_busy(1u);
    if (!allowed()) return dx_busy(2u);
    return CARD_FREE() || dx_busy(3u);
}
static uint32_t log_places(void) {
    uint32_t at=RD32(0x00E7D554u);
    return (at>=0x1000u && at<0x10000000u && !(at&3u) &&
           !RD32(at+0x1Cu) && !RD32(at+0x2Cu)) || dx_busy(4u);
}
static void log_retire(uint32_t why) {
    uint32_t accepted=__atomic_fetch_or(&CL.head,CL_CLOSED,__ATOMIC_ACQ_REL);
    CL_PUT(CL.retired,why);
    gfxp_capture_write_error=why;
    dx_state(DX_GP,why);
    if (why==LOG_FAULT || why==LOG_UNCLOSED) dx_busy(15u);
    if (why!=LOG_DISABLED && why!=LOG_MARKER && why!=LOG_EXHAUSTED) dx_first(DX_FIRST,15u);
    gfxp_capture_write_lost+=accepted-CL.tail;
    /* A late callback may still reference the buffer. Never recycle it. */
}
static void log_finish(uint32_t error) {
    uint32_t n=CL.batch;
    CL.batch=CL.waiting=0u;
    CL_PUT(CL.tail,CL.tail+n);
    if (!error) {
        gfxp_capture_written+=n;
        dx_first(DX_GP,0u);
        dx_state(DX_IO,0u);
        CL.consecutive=0;
        return;
    }
    gfxp_capture_write_lost+=n;
    gfxp_capture_write_error=error;
    dx_state(DX_GP,error);
    dx_first(DX_FIRST,15u);
    CL.failed_at=ms(); CL.cool=1u;
    if (++CL.consecutive>=3u) log_retire(error);
}
static void log_answer(int32_t status,uint32_t aux) {
    /* The card service only publishes its result. No nesting of card calls. */
    CL.answered_ms=ms(); CL.status=status; CL.aux=aux;
    CL_PUT(CL.answered,1u);
    wake();
}
static void log_begin(uint32_t op) {
    if (op!=LOG_CLOSE)
        dx_state(DX_IO, op==LOG_WRITE ? 13u : CL.active==LOG_VERIFY ? 14u :
                 CL.active==LOG_MARK ? 8u : CL.active==LOG_CREATE ? 12u : 11u);
    CL.op=op; CL.since=ms();
    CL_PUT(CL.answered,0u);
}
static void log_release(void) {
    CL.op=LOG_IDLE; CL.fh=0u;
    CARD_GIVE();
}
static void log_ambiguous(uint32_t why) {
    /* Same quarantine as the public screenshot writer. No speculative close
     * of a handle which may already have been reassigned after a remount. */
    CARD_STUCK=1u;
    log_retire(why);
}
static void log_open(void) {
    CL.error=0u;
    if (!log_drive()) { log_release(); log_retire(LOG_OFFLINE); return; }
    const char *path=CL.active==LOG_MARK?log_marker:CL.name;
    if (CL.active==LOG_CREATE) {
        /* As in scr_fw_open: the normal wrapper treats writes as photographs.
         * Use the published driver open for a new file only. */
        typedef uint32_t (*Open)(void (*)(int32_t,uint32_t),const char *,uint32_t);
        Open create=(Open)(uintptr_t)RD32(CL.driver+LOG_FS_DRIVER_OPEN);
        if (!create) { dx_first(DX_FIRST,15u); log_release(); log_retire(LOG_DISABLED); return; }
        log_begin(LOG_OPEN);
        CL.fh=create(log_answer,path,LOG_FS_MODE_CREATE_WRITE);
    } else {
        log_begin(LOG_OPEN);
        CL.fh=FS_OPEN(log_answer,path,0u);
    }
}
static void log_close(void) {
    if (!CL.fh || !log_drive()) { log_ambiguous(LOG_OFFLINE); return; }
    log_begin(LOG_CLOSE);
    FS_CLOSE(log_answer,CL.fh,0u,0u);
}
static void log_opened(int32_t status,uint32_t aux) {
    if (status) {
        if ((CL.active==LOG_PROBE || CL.active==LOG_CONFIRM) && status==MISSING && CL.fh) {
            if (CL.active==LOG_PROBE) {
                CL.hi=CL.number;
                log_release();
                return;
            }
            /* Only 'not found' can authorize creation. Keep the loader's
             * sole reservation across this handoff. Other errors are fatal. */
            if ((uint32_t)(ms()-CL.answered_ms)<TURN_MS && log_drive() && log_quiet() && log_places()) {
                CL.cursor=CL.number;  /* never retry a path after issuing create */
                CL.active=LOG_CREATE;
                log_open();
                return;
            }
            log_release(); CL.active=LOG_MARK;
            return;
        }
        if (CL.active==LOG_MARK && (status!=MISSING || !CL.fh)) dx_first(DX_FIRST,15u);
        log_release();
        if (CL.active==LOG_PROBE || CL.active==LOG_CONFIRM) log_retire(LOG_CHECK);
        else if (CL.active==LOG_MARK) log_retire(LOG_MARKER);
        else log_finish(CL.active==LOG_CREATE?LOG_NEW:LOG_SHORT);
        return;
    }
    if (!CL.fh || (CL.active!=LOG_CREATE && aux!=CL.fh)) {
        log_ambiguous(LOG_FAULT);
        return;
    }
    if (CL.active==LOG_PROBE || CL.active==LOG_CONFIRM) { log_close(); return; }
    /* The open itself may light the activity lamp. Test the actual shooting
     * predicate plus USB/mode here, keeping the full lamp guard before open. */
    if (RD8(0x03381591u) || !allowed() || !UI_FREE()) { CL.error=LOG_BUSY; log_close(); return; }
    if (CL.active==LOG_CREATE) {
        pro_hwlut_dcache_clean_range(log_payload,CL.used,0);
        typedef int32_t (*Write)(void (*)(int32_t,uint32_t),uint32_t,uint32_t,const void *);
        log_begin(LOG_WRITE);
        (void)((Write)(uintptr_t)LOG_FW_FS_WRITE)(log_answer,CL.fh,CL.used,log_payload);
    } else {
        pro_hwlut_dcache_clean_inv_range(log_readback,LOG_BYTES,0);
        log_begin(LOG_READ);
        FS_READ(log_answer,CL.fh,CL.active==LOG_MARK?sizeof log_enable:CL.used+1u,log_readback);
    }
}
static void log_read_done(int32_t status,uint32_t n) {
    pro_hwlut_dcache_clean_inv_range(log_readback,LOG_BYTES,0);
    uint32_t marker=CL.active==LOG_MARK;
    const char *expected=marker?log_enable:log_payload;
    uint32_t length=marker?sizeof log_enable-1u:CL.used;
    uint32_t ok=!status && n==length;
    for (uint32_t i=0;ok && i<length;++i) ok=(log_readback[i]==expected[i]);
    if (!ok && marker) dx_first(DX_FIRST,15u);
    if (!ok) CL.error=marker?LOG_MARKER:LOG_SHORT;
    log_close();
}
static void log_closed(int32_t status) {
    if (status) { log_ambiguous(LOG_UNCLOSED); return; }
    log_release();
    if (CL.error==LOG_MARKER || CL.error==LOG_TIMEOUT) { log_retire(CL.error); return; }
    if (CL.error==LOG_BUSY) {
        /* If data was already written, resume verification only. */
        if (CL.active!=LOG_VERIFY) CL.active=LOG_MARK;
        return;
    }
    if (CL.error) { log_finish(CL.error); return; }
    switch (CL.active) {
    case LOG_MARK:
        CL.lo=CL.cursor; CL.hi=CL.linear=0u;
        CL.active=LOG_PROBE;
        break;
    case LOG_CONFIRM:
        /* A file appeared after the search. Preserve it and start above it. */
        CL.cursor=CL.number; CL.hi=CL.linear=0u;
        CL.active=LOG_PROBE;
        /* fall through */
    case LOG_PROBE:
        CL.lo=CL.number;
        break;
    case LOG_CREATE:
        CL.active=LOG_VERIFY;
        break;
    default:
        log_finish(LOG_OK);
        break;
    }
}
static void log_advance(void) {
    if (!CL_GET(CL.answered)) {
        if (!log_drive()) { log_ambiguous(LOG_OFFLINE); return; }
        if ((uint32_t)(ms()-CL.since)<LOG_IO_MS) return;
        if (!CL_GET(CL.answered)) { log_ambiguous(LOG_TIMEOUT); return; }
    }
    int32_t status=CL.status;
    uint32_t n=CL.aux;
    /* Deadline is measured at callback entry, not when the low priority
     * consumer next runs. A successful close always releases the reservation. */
    uint32_t late=(uint32_t)(CL.answered_ms-CL.since)>=LOG_IO_MS;
    if (CL.op==LOG_CLOSE) {
        if (late) CL.error=LOG_TIMEOUT;
        log_closed(status);
        return;
    }
    if (!log_drive()) { log_ambiguous(LOG_OFFLINE); return; }
    if (late) {
        if (CL.op==LOG_OPEN && status) { log_release(); log_retire(LOG_TIMEOUT); return; }
        if (!CL.fh || (CL.op==LOG_OPEN && CL.active!=LOG_CREATE && n!=CL.fh)) {
            log_ambiguous(LOG_TIMEOUT);
            return;
        }
        CL.error=LOG_TIMEOUT;
        log_close();
        return;
    }
    if (CL.op==LOG_OPEN) log_opened(status,n);
    else if (CL.op==LOG_READ) log_read_done(status,n);
    else if (CL.op==LOG_WRITE) {
        /* The screenshot API only defines status. A zero status is never
         * counted as success without a separate exact-length readback. */
        if (status) CL.error=LOG_OUTPUT;
        log_close();
    }
}
static uint32_t gfxp_log_pending(void) {
    return !CL_GET(CL.retired) && CL_GET(CL.head)!=CL.tail;
}
/* A full message queue can lose a wake. Never wait indefinitely for the
 * first photograph. When idle, check RAM only, at most once every 2 s. */
static uint32_t gfxp_log_wait(uint32_t wait) {
    if (CL_GET(CL.retired)) return wait;
    uint32_t bound=gfxp_log_pending()?TURN_MS:LOG_IDLE_MS;
    return wait<bound?wait:bound;
}
static void gfxp_log_work(void) {
    if (!CL_GET(CL.retired) && CL.op!=LOG_IDLE) { log_advance(); return; }
    work(); /* existing LUT and other read requests have priority */
    if (!gfxp_log_pending()) return;
    if (CARD_STUCK || s_io.busy) { log_retire(LOG_FAULT); return; }
    if (!log_drive()) { log_retire(LOG_OFFLINE); return; }
    if (CL.cool && (uint32_t)(ms()-CL.failed_at)<LOG_COOL_MS) return;
    CL.cool=0u;
    /* Playback, video, USB and ordinary still saves deliberately suspend
     * logging. Check drive identity above, but never expire rows for them.
     * Re-read the enable marker after suspension before any new create. */
    if (!log_quiet()) {
        CL.waiting=0u;
        if (CL.active==LOG_PROBE) CL.active=LOG_MARK;
        return;
    }
    if (!CL.waiting) { CL.waiting=1u; CL.since_busy=ms(); }
    if ((uint32_t)(ms()-CL.since_busy)>=LOG_BUSY_MS) {
        if (!CL.batch) log_prepare(CL_GET(CL.head)-CL.tail);
        log_finish(LOG_BUSY);
        return;
    }
    if (!log_places()) return;
    if (!CL.batch) log_prepare(CL_GET(CL.head)-CL.tail);
    if (CL.used>LOG_FILE_BYTES) { log_retire(LOG_FAULT); return; }
    if (!CARD_TAKE()) { dx_busy(6u); return; }
    if (!log_drive() || !log_quiet() || !log_places()) { log_release(); return; }
    CL.waiting=0u; /* busy timeout measures only a stalled claim, never a scan */
    if (CL.active==LOG_PROBE && !log_probe()) { log_release(); log_retire(LOG_EXHAUSTED); return; }
    log_open();
}
#undef CL
#undef CL_GET
#undef CL_PUT
#undef CL_CLOSED
#undef LOG_ORIGIN
#endif

