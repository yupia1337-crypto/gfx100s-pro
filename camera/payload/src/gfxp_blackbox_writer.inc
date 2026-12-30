/* SPDX-License-Identifier: GPL-2.0-only
 * 0.26.01 BB pages in GFXBOX. Both opt-ins and GP pages remain in GFXLOG.
 * Only the existing task 146 starts file operations. An observer writes RAM
 * only. The file callback publishes a result and never starts another call.
 */
#if defined(PRO_CARD_SIM) && !defined(GFXP_CAPTURE_WRITER_TEST)
#define gfxp_bb_work gfxp_log_work
uint32_t gfxp_diag_pending(void) { return 0u; }
#define gfxp_bb_wait(w) gfxp_log_wait(w)
uint32_t gfxp_bb_status(void) { return GFXP_BB_UNKNOWN; } /* reader-only host fixture */
#else

#ifdef GFXP_CAPTURE_WRITER_TEST
#define BB_ORIGIN "SIM"
#else
#define BB_ORIGIN "CAMERA"
#endif
#define BB_PREFIX GFXP_BB_VERSION "," BB_ORIGIN ","
#define BB_GET(v) __atomic_load_n(&(v),__ATOMIC_ACQUIRE)
#define BB_PUT(v,x) __atomic_store_n(&(v),(x),__ATOMIC_RELEASE)
#define BB_CLOSED 0x80000000u
#define GP s_capture_log
#define BB s_blackbox
enum { BB_CAP = 160, BB_BATCH = 8, BB_LIMIT = 9999, BB_SESSION_CAP = 256,
       BB_WINDOW_MS = 2000, BB_FOLLOW_MS = 250, BB_HEARTBEAT_MS = 60000, BB_SCAN_MS = 30000,
       BB_OFFSET = 1024, BB_FILE_BYTES = 1024 };
enum { BB_IDLE, BB_MARK, BB_SCAN, BB_TAIL, BB_PROBE, BB_CONFIRM, BB_CREATE, BB_VERIFY, BB_EMPTY };
enum { BB_OK, BB_FLAG, BB_CARD, BB_NO_ROOM, BB_DIRECTORY, BB_UNKNOWN, BB_COLLISION,
       BB_IO, BB_TIME, BB_QUARANTINE, BB_POWER, BB_STALL, BB_INCOMPLETE, BB_DISABLED };
/* Only GP uses bytes 0..1023. Both protocols share a single RX area and
 * operation at a time. A GP queued between BB write and verify cannot change
 * the BB payload, and a late reply cannot recycle a quarantined buffer. */
#define BB_OUT (log_payload + BB_OFFSET)
_Static_assert(LOG_FILE_BYTES == BB_OFFSET && BB_OFFSET%64==0 &&
               BB_OFFSET + BB_FILE_BYTES == sizeof log_payload && BB_FILE_BYTES < LOG_BYTES,
               "Shared capture buffers changed");
_Static_assert(BB_LIMIT<=9999u && BB_SESSION_CAP*BB_BATCH<=9999u && BB_BATCH<=9u &&
               sizeof(GFXP_BB_COLUMNS)-1u+(BB_BATCH+1u)*(sizeof(BB_PREFIX)-1u+
               4u+4u+1u+4u+10u+2u+10u+10u+10u+8u+2u)<=BB_FILE_BYTES, "Check row budget");
static const char bb_flag[]=GFXP_LOG_ROOT "BLACKBOX.TXT";
static const char bb_enable[]=GFXP_BB_MARKER;
static const char bb_header[]=GFXP_BB_COLUMNS;
PRO_ROOM_BSS static GfxpBlackboxEvent bb_queue[BB_CAP];
static struct {
    uint32_t head,tail,producer,lost,retired;
    uint32_t began,last,phase,op,slot,driver,fh,started,answer,answered,aux,error;
    int32_t status;
    uint32_t session,number,seq,events,count,used,last_kind,prior,old;
    uint32_t files,probes,scan_cost,probe,hi,look;
    uint32_t waiting,busy_at,paused,restarts,checks,settle,renewed,diagnostic,follow;
    char path[sizeof(GFXP_BB_PAGE)];
} s_blackbox;
static uint32_t bb_movie_head;
extern uint32_t gfxp_wall_pref;
static uint32_t wall_resume_code;
extern unsigned gfxp_wall_restore(uint32_t);
/* RAM diagnostics for integration tests. Never treated as proof of power-off. */
volatile uint32_t gfxp_bb_written, gfxp_bb_error, gfxp_bb_session, gfxp_bb_prior, gfxp_bb_old;

/* No polling, wake, marker lookup or writes from a menu callback.
 * Read completion before retirement. Never report earlier success in
 * preference to an already published stop or card-service fault. */
__attribute__((used,noinline))
uint32_t gfxp_bb_status(void) {
    uint32_t written=BB_GET(gfxp_bb_written), reason=BB_GET(BB.retired);
    if (BB_GET(gfxp_bb_final) || reason==BB_POWER) return 5u;
    if (reason==BB_DISABLED) return 2u;
    if (reason==BB_NO_ROOM) return 3u;
    if (reason || CARD_STUCK) return 4u;
    return written?1u:0u;
}

/* Count only accepted events not yet verified, including an in-flight
 * page. The stop bit never contributes to the count. After a permanent
 * stop this is the unconfirmed remainder, not a promise of more writes.
 * The panel only reads RAM. Bound a sample straddling queue progress. */
__attribute__((used,noinline))
uint32_t gfxp_diag_pending(void) {
    uint32_t tail=BB_GET(BB.tail), n=(BB_GET(BB.head)&~BB_CLOSED)-tail;
    return n>BB_CAP ? BB_CAP : n;
}

static void bb_lost(void) {
    uint32_t n=BB_GET(BB.lost);
    if (n!=UINT32_MAX && !__atomic_compare_exchange_n(&BB.lost,&n,n+1u,1,
            __ATOMIC_RELAXED,__ATOMIC_RELAXED)) BB_PUT(BB.lost,UINT32_MAX);
}
__attribute__((used,noinline))
uint32_t gfxp_blackbox_enqueue(const GfxpBlackboxEvent *e) {
    if (!e) return 0u;
    uint32_t kind=e->kind;
    /* Latch before *any* rejection, including no BB marker, busy and full.
     * No wake, write, wait or attempt to persist the final notification. */
    if (kind==GFXP_BB_EXIT_STAGE) BB_PUT(gfxp_bb_final,1u);
    if (BB_GET(BB.retired) || !((kind>=GFXP_BB_ACTIVE && kind<=GFXP_BB_STORAGE) ||
                                  kind==GFXP_BB_GP_REF || kind==GFXP_BB_VIDEO || kind==GFXP_BB_WALL || kind==GFXP_BB_DOWN)) return 0u;
    uint32_t zero=0u;
    if (!__atomic_compare_exchange_n(&BB.producer,&zero,1u,1,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) {
        bb_lost(); return 0u;
    }
    uint32_t h=BB_GET(BB.head), used=h-BB_GET(BB.tail);
    uint32_t cap=kind==GFXP_BB_POWER_REQ || kind==GFXP_BB_EXIT_STAGE ? BB_CAP : BB_CAP-2u;
    uint32_t copied=0u;
    if (!(h&BB_CLOSED) && used<cap) {
        volatile GfxpBlackboxEvent *d=&bb_queue[h%BB_CAP];
        d->tick10=e->tick10; d->kind=kind; d->a=e->a; d->b=e->b;
        copied=__atomic_compare_exchange_n(&BB.head,&h,h+1u,1,__ATOMIC_RELEASE,__ATOMIC_RELAXED);
    }
    BB_PUT(BB.producer,0u);
    if (!copied) bb_lost();
    else if ((kind==GFXP_BB_VIDEO && e->a-12u<5u) ||
             (kind==GFXP_BB_FOCUS && e->a-2u<2u)) BB_PUT(bb_movie_head,h+1u);
    return copied;
}

static void bb_stop(uint32_t reason) {
    __atomic_fetch_or(&BB.head,BB_CLOSED,__ATOMIC_ACQ_REL);
    BB_PUT(BB.retired,reason);
    gfxp_bb_error=reason;
    dx_state(DX_BB,reason);
    if (reason==BB_QUARANTINE) dx_busy(15u);
    if (reason!=BB_POWER && reason!=BB_DISABLED && reason!=BB_NO_ROOM) dx_first(DX_FIRST,14u);
}
static void bb_name(uint32_t number) {
    static const char pattern[]=GFXP_BB_PAGE;
    for (uint32_t i=0;i<sizeof pattern;++i) BB.path[i]=pattern[i];
    for (uint32_t i=0;i<6u;++i) {
        BB.path[sizeof pattern-6u-i]=(char)('0'+number%10u);
        number/=10u;
    }
}
/* GP.used is private to task 146. Borrow its existing decimal encoder with
 * a separate aligned destination while this task is neither waiting nor
 * switching files. Restore GP.used before submitting any asynchronous work. */
static void bb_field(uint32_t n) { log_num(n); log_ch(','); }
static void bb_row(uint32_t seq, uint32_t tick, uint32_t kind, uint32_t a, uint32_t b, uint32_t lost) {
    log_txt(BB_PREFIX); bb_field(BB.session); bb_field(BB.number); bb_field(BB.count);
    bb_field(seq); bb_field(tick); bb_field(kind); bb_field(a); bb_field(b);
    log_num(lost); log_txt("\r\n");
}
static void bb_prepare(void) {
    uint32_t save=GP.used, seq=BB.seq, first=seq?0u:2u;
    uint32_t n=BB_GET(BB.head)-BB.tail, lost=BB_GET(BB.lost);
    uint32_t beat=!first && !n;
    uint32_t pref=BB_GET(gfxp_wall_pref);
    if (!pref) pref=wall_resume_code; /* menu open during the first read */
    if (pref) first+=1u+beat;
    if (n>BB_BATCH-first) n=BB_BATCH-first;
    uint32_t tick=n?bb_queue[BB.tail%BB_CAP].tick10:TICKS;
    BB.events=n; BB.count=n+first; BB.diagnostic=0u;
    if (!BB.count) BB.count=1u;
    GP.used=BB_OFFSET;
    log_txt(bb_header);
    if (!seq) {
        bb_row(++seq,tick,GFXP_BB_START,0u,0u,lost);
        bb_row(++seq,tick,GFXP_BB_PRIOR,BB.old,BB.prior,lost);
        BB.last_kind=GFXP_BB_PRIOR;
    }
    if (pref) {
        bb_row(++seq,tick,GFXP_BB_MENU,9u,pref,lost);
        BB.last_kind=GFXP_BB_MENU;
    }
    if (beat) {
        bb_row(++seq,tick,GFXP_BB_BEAT,0u,0u,lost);
        BB.last_kind=GFXP_BB_BEAT;
    }
    for (uint32_t i=0;i<n;++i) {
        const GfxpBlackboxEvent *e=&bb_queue[(BB.tail+i)%BB_CAP];
        tick=e->tick10; BB.last_kind=e->kind;
        /* Pure menu navigation and power notices use the normal cadence. */
        BB.diagnostic |= e->kind>=GFXP_BB_FILTER;
        bb_row(++seq,tick,e->kind,e->a,e->b,lost);
    }
    bb_row(seq,tick,GFXP_BB_PAGE_END,0u,0u,lost);
    BB.used=GP.used-BB_OFFSET;
    GP.used=save;
}

/* Inspect just the highest enumerated block. A page seal authenticates
 * neither the recording nor a power-down. It only checks row completeness. */
static uint32_t bb_text(const char **p,const char *end,const char *want) {
    while (*want) {
        if (*p==end || **p!=*want++) return 0u;
        ++*p;
    }
    return 1u;
}
static uint32_t bb_decimal(const char **p,const char *end,char delim,uint32_t *out) {
    const char *start=*p;
    uint32_t n=0u;
    while (*p<end && **p!=delim) {
        uint32_t digit=(uint32_t)(**p-'0');
        if (digit>9u || (*p!=start && !n) || n>(UINT32_MAX-digit)/10u) return 0u;
        n=n*10u+digit;
        ++*p;
    }
    if (*p==end || *p==start) return 0u;
    ++*p;
    *out=n;
    return 1u;
}
/* Only the published event domains can support a positive prior verdict.
 * An unfamiliar stage must not turn a subsequent exit tag into evidence. */
static uint32_t bb_custom(uint32_t n) { return (n<=9u && n!=3u) || n-13u<39u; }
static uint32_t bb_card_key(uint32_t n) { return n<=51u && n!=3u; }
static PRO_ROOM_CODE uint32_t bb_menu_value(uint32_t packed) {
    uint32_t value=packed&255u;
    switch (packed>>8) {
    case 0x451u: case 0x454u: return value<=37u;
    case 0x7d9u: return bb_custom(value);
    case 0x80fu: return value<3u;
    case 0x80du: case 0x80eu: return value<4u;
    case 0x81fu: return value<2u;
    case 0x82fu: return value<=4u;
    case 0x830u: return value<15u;
    case 0x831u: return value<6u;
    case 0x832u: case 0x833u: return value<5u;
    case 0x834u: case 0x835u: return value<4u;
    default: return 0u;
    }
}
/* Mirror the recorded short-circuit order only. No UI or video state reads. */
static uint32_t bb_video_value(uint32_t a,uint32_t b) {
    if (a>=12u && a<=15u)
        return b==0x4000u || (b>=0x8000u && b<=0xffffu &&
               ((b>>3)&7u)<=6u && ((b>>6)&7u)<=6u && ((b>>9)&7u)<=4u);
    if (a==8u || a==9u) return b<=2u;
    if (a==10u || a==11u) return b<=1u;
    if (a==7u) return b<=1u; /* 2880 row left / entered */
    /* 2880 size-list transition only. Bits 4..9 hold the original
     * unequal, supported UI rates on both sides of one stock commit. */
    if ((a==5u || a==6u) && !(b&~0x3f0u)) {
        uint32_t rec=(b>>4)&7u, play=b>>7;
        return rec>=1u && rec<=4u && play>=1u && play<=4u && rec!=play;
    }
    if (!a || a>4u || b>65535u) return 0u;
    uint32_t flags=b&15u, rates=b>>4, first=rates&7u;
    if (!(a&1u)) /* UI/service forwarded, not proof of recording */
        return flags==15u && first>=1u && first<=4u && rates==first*(1u+8u+64u+512u);
    if (flags>7u) return 0u;
    if (flags!=7u) return !rates;
    if (!first || first>4u) return first!=7u && rates==first;
    for (uint32_t i=1u;i<4u;++i) {
        rates>>=3;
        uint32_t next=rates&7u;
        if (next!=first) return next!=7u && rates==next;
    }
    return 0u; /* four matching legal values cannot be a rate refusal */
}
extern uint32_t gfxp_preview_valid(uint32_t,uint32_t);
static uint32_t bb_known(uint32_t k,uint32_t a,uint32_t b,uint32_t modern) {
    switch (k) {
    case GFXP_BB_ACTIVE: case GFXP_BB_BEAT: return !a && !b;
    case GFXP_BB_MENU:
        if (a==9u || a==10u) return b-1u<(modern?270u:108u);
        if (!modern && (b>>8)==0x830u && (b&255u)>=6u) return 0u;
        if (a==1u || a==2u) return !b;
        if (a==7u) return b>=1u && b<=3u;
        if (b-0x7d991u<3u) return a>=3u && a<=6u;
        if ((b>>8)-0x830u<6u) return a==8u && bb_menu_value(b);
        return ((a>=3u && a<=6u) || a==8u) && bb_menu_value(b);
    case GFXP_BB_FILTER:
        if (a-10u<4u) return gfxp_preview_valid(a,b);
        if (a==1u) return !b || (b>=32u && b<=34u);
        if (a==2u) return bb_card_key(b);
        if (a==3u) return !b || (b>=32u && b<=37u);
        if (a==4u || a==5u) return b<=6u;
        if (a==8u || a==9u) return b>=1u && b<=7u;
        return (a==6u || a==7u) && b>=1u && b<=4u;
    case GFXP_BB_LUT:
        /* card_lut() also accepts film USER .CUBE (0x23), always from SD. */
        if (a==4u) return b>=4u && b<=8u;
        return ((a>=1u && a<=3u) || a==5u) && ((b && bb_card_key(b)) || b==52u); /* 35 USER.CUBE, 52 Y23 */
    case GFXP_BB_DOWN:
        return a-1u<3u && (b==1u || (b>=12u && b<=23u));
    case GFXP_BB_FOCUS:
        return (a==1u && b<=2u) || (a==2u && b-1u<11u) || (a==3u && b-12u<12u);
    case GFXP_BB_SHUTTER: return a>=1u && a<=4u && !b;
    case GFXP_BB_PROCESS:
        if (a==7u) return 1u;
        if (a==8u) return !(b>>24) && (b&255u)<=12u;
        if (a==9u) return b && !(b&0xfff8f8f8u);
        if (a==3u) return b-1u<79u;
        if (a==4u) return b-2u<13u;
        if (a==5u) return b<=65535u;
        if (a==6u) return b<=3u;
        return (a==1u && b>=1u && b<=3u) || (a==2u && b>=1u && b<=7u);
    case GFXP_BB_SAVE:
        /* Current component and identity failure. No path or GP inferred. */
        if (a==10u) return b<48u && ((b&15u)-1u)<8u;
        if (a==9u) return b-1u<7u;
        if (a==6u) return b>=1u && b<=18u;
        if (a==7u) return b>=1u && b<=3u;
        if (a==8u) return b>=50u && b<=150u && b%25u==0u;
        return a>=1u && a<=5u && (b==1u || b==2u);
    case GFXP_BB_STORAGE:
        if (a==26u) return b>=1u && b<=6u;
        return (a>=1u && a<=4u && !b) || (a==5u && (b<=3u || b==GFXP_BB_UNKNOWN));
    case GFXP_BB_GP_REF: return a && !b;
    case GFXP_BB_VIDEO: return a==16u ? modern && b<=5u : bb_video_value(a,b);
    case GFXP_BB_WALL:
        if (a==10u) return b-1u<(modern?270u:108u);
        if (a==11u) return b<2u;
        if (a==6u) return b<=6u;
        if (a==7u) return (b>>2)<(modern?15u:6u) && (b&3u)-1u<2u;
        if (a==8u) return !b || ((b&0x80000001u)==1u && ((b>>1)&2047u)<=1024u);
        return (a==1u && b-1u<6u) || (a==2u && b<3u) ||
               ((a==3u || a==5u) && b<2u) || (a==4u && b<4u);
    default: return 0u;
    }
}
static uint32_t bb_prior(uint32_t length) {
    const uint32_t unknown=GFXP_BB_PRIOR_UNKNOWN;
    /* Fast enumeration proves only the prefix. Keep prior UNKNOWN when
     * sparse, but allow a complete self-contained local display option. */
    uint32_t pref=0u, legacy=0u, trusted=BB.files==BB.old;
    if (length>BB_FILE_BYTES) return unknown;
    const char *p=log_readback, *end=p+length;
    if (!bb_text(&p,end,bb_header)) return unknown;
    uint32_t session=0u,count=0u,seq=0u,tick=0u,prior=GFXP_BB_PRIOR_ACTIVE;
    uint32_t last_ref=0u,last_beat=0u,beat_seen=0u;
    const char *prefix=BB_PREFIX;
    const char *probe=p;
    uint32_t modern=bb_text(&probe,end,BB_PREFIX);
    if (!modern) {
        probe=p;
        if (bb_text(&probe,end,"0.26.02," BB_ORIGIN ",")) prefix="0.26.02," BB_ORIGIN ",";
        else prefix="0.26.01," BB_ORIGIN ",";
    }
    for (uint32_t i=0u;i<=BB_BATCH;++i) {
        uint32_t v[9];
        if (!bb_text(&p,end,prefix)) return unknown;
        for (uint32_t j=0;j<9u;++j)
            if (!bb_decimal(&p,end,j==8u?'\r':',',v+j)) return unknown;
        if (p==end || *p++!='\n' || v[1]!=BB.old) return unknown;
        if (v[8]) trusted=0u;
        const uint32_t k=v[5],a=v[6],b=v[7];
        if (!i) {
            session=v[0]; count=v[2];
            if (!session || session>BB.old || !count || count>BB_BATCH ||
                BB.old-session>=BB_SESSION_CAP) return unknown;
            uint32_t offset=BB.old-session;
            if (!offset) {
                if (count<2u || v[3]!=1u) return unknown;
            } else if (v[3]<offset+2u || v[3]>offset*BB_BATCH+1u) return unknown;
        }
        if (v[0]!=session || v[2]!=count) return unknown;
        if (i==count) {
            if (k!=GFXP_BB_PAGE_END || a || b || v[3]!=seq || v[4]!=tick || p!=end)
                return unknown;
            /* 0.23.02 had no saved preference. For an old page with a
             * successful load + legacy diagnostic use this kit's requested
             * upgrade default (01, positive, still), never any RAM contents. */
            /* Keep the saved library slot and motion. Every boot starts
             * positive even after OFF/INVERT. A current UI commit still wins
             * through gfxp_wall_restore's compare/exchange. */
            wall_resume_code = pref ? 2u + 3u*((pref-1u)/3u) : legacy==3u ? 2u : 0u;
            return trusted ? prior : unknown;
        }
        if (i && (v[3]!=seq+1u || (int32_t)(v[4]-tick)<0)) return unknown;
        seq=v[3]; tick=v[4];
        if (seq==1u) { if (k!=GFXP_BB_START || a || b) return unknown; continue; }
        if (seq==2u) {
            if (k!=GFXP_BB_PRIOR || a>=session || b>unknown || (!b && (a || session!=1u)) ||
                (b && b!=unknown && (!a || a+1u!=session))) return unknown;
            continue;
        }
        if (k==GFXP_BB_POWER_REQ || k==GFXP_BB_EXIT_STAGE) {
            if (!a || a>3u || b || (prior==GFXP_BB_PRIOR_EXIT && k==GFXP_BB_POWER_REQ)) return unknown;
            prior=k==GFXP_BB_EXIT_STAGE?GFXP_BB_PRIOR_EXIT:GFXP_BB_PRIOR_REQUEST;
        } else {
            if (prior!=GFXP_BB_PRIOR_ACTIVE || !bb_known(k,a,b,modern)) return unknown;
            if (k==GFXP_BB_MENU && a==9u) {
                if (pref || i!=(session==BB.old?2u:0u)) return unknown;
                pref=b;
            }
            if (k==GFXP_BB_WALL) {
                if (a==1u && b==1u) legacy|=1u;
                if (a==8u) legacy|=2u;
            }
            if (k==GFXP_BB_GP_REF) {
                if (a<=last_ref) return unknown;
                last_ref=a;
            }
            if (k==GFXP_BB_BEAT) {
                if (beat_seen && tick-last_beat<BB_HEARTBEAT_MS/10u) return unknown;
                last_beat=tick; beat_seen=1u;
            }
        }
    }
    return unknown;
}

static uint32_t bb_drive(void) {
    if (!ready('A')) return 0u;
    uint32_t slot=RD32(LOG_FS_SLOT_MAP_ADDR);
    if (slot>=2u) { dx_state(DX_DRIVE,2u); return dx_busy(5u); }
    uint32_t driver=RD32(LOG_FS_VTABLE_TBL_ADDR+4u*slot);
    if (!driver || (driver&3u) || (BB.driver && (BB.driver!=driver || BB.slot!=slot))) { dx_state(DX_DRIVE,3u); return dx_busy(5u); }
    BB.slot=slot; BB.driver=driver;
    return 1u;
}
static void bb_reply(int32_t status,uint32_t aux) {
    BB.answer=ms(); BB.status=status; BB.aux=aux;
    BB_PUT(BB.answered,1u);
    wake();
}
static void bb_begin(uint32_t op) {
    if (op!=LOG_CLOSE)
        dx_state(DX_IO, op==LOG_WRITE ? 13u : BB.phase==BB_SCAN ? 10u : BB.phase==BB_VERIFY ? 14u :
                 BB.phase==BB_MARK ? 9u : BB.phase==BB_CREATE ? 12u : 11u);
    BB.op=op; BB.started=ms(); BB_PUT(BB.answered,0u);
}
static void bb_release(void) {
    BB.fh=0u; BB.op=LOG_IDLE;
    CARD_GIVE();
}
static void bb_ambiguous(void) {
    /* Unknown handle ownership. No guessed close and no buffer reuse. */
    CARD_STUCK=1u;
    bb_stop(BB_QUARANTINE);
    if (!BB_GET(GP.retired)) log_retire(LOG_FAULT);
}
static void bb_close(void) {
    if (!BB.fh || !bb_drive()) { bb_ambiguous(); return; }
    bb_begin(LOG_CLOSE);
    FS_CLOSE(bb_reply,BB.fh,0u,0u);
}
static void bb_next_block(void) {
    if (BB.old>=BB_LIMIT) { bb_stop(BB_NO_ROOM); return; }
    BB.session=BB.number=BB.old+1u;
    gfxp_bb_prior=BB.prior; gfxp_bb_old=BB.old;
    bb_name(BB.number);
    BB.phase=BB_MARK; /* Recheck opt-in after history lookup, before probing. */
}
/* One explicit 8.3 name per turn. Check a short contiguous prefix,
 * then double and bisect. Look two names beyond a candidate hole.
 * files counts only the proven prefix. A jump or hole gives UNKNOWN,
 * and even a proven prefix says nothing about unseen higher pages.
 * Search misses do not authorize a create, even on the first page. */
static PRO_ROOM_CODE void bb_scanned(uint32_t exists) {
    if (BB.scan_cost>=BB_SCAN_MS) { bb_stop(BB_STALL); return; }
    uint32_t n=BB.probe;
    if (exists) {
        if (n==BB.files+1u) BB.files=n;
        BB.old=n;
        if (BB.look) BB.hi=BB.look=0u;
    } else if (!BB.look) BB.hi=n;
    if (BB.old<BB_LIMIT) {
        if (!BB.hi) {
            BB.probe=n<8u?n+1u:n*2u;
            if (BB.probe>BB_LIMIT) BB.probe=BB_LIMIT;
            return;
        }
        if (BB.hi>BB.old+1u) {
            BB.probe=BB.old+(BB.hi-BB.old)/2u;
            return;
        }
        if (BB.hi+BB.look<BB_LIMIT && BB.look<2u) {
            ++BB.look;
            BB.probe=BB.hi+BB.look;
            return;
        }
    }
    if (BB.old) {
        bb_name(BB.old);
        BB.phase=BB_TAIL;
    } else {
        BB.prior=GFXP_BB_PRIOR_NONE;
#if defined(__arm__) && !defined(PRO_CARD_SIM)
        if (!BB_GET(gfxp_wall_pref)) wall_resume_code=2u;
#endif
        bb_next_block();
    }
}
static void bb_abort_scan(void) {
    /* A LUT lookup cannot disturb a named probe. No cursor to invalidate.
     * Keep the existing driver identity, gate and opt-in checks. */
}
static PRO_ROOM_CODE void bb_submit(void) {
    if (!bb_drive()) { bb_release(); bb_stop(BB_CARD); return; }
    if (!log_quiet() || !log_places()) {
        if (BB.phase==BB_CREATE) BB.phase=BB_MARK;
        bb_release(); return;
    }
    BB.error=0u;
    /* The first page needs a second marker read after history, and a real
     * interruption may invalidate the scan. Bound even adversarial churn. */
    if (BB.phase==BB_MARK && ++BB.checks>5u) { bb_release(); bb_stop(BB_STALL); return; }
    if (BB.phase==BB_SCAN) {
        if (!BB.probes) BB.probe=1u;
        if (++BB.probes>48u || !BB.probe || BB.probe>BB_LIMIT) {
            bb_release(); bb_stop(BB_DIRECTORY); return;
        }
        bb_name(BB.probe);
    }
    if (BB.phase==BB_CREATE) {
        typedef uint32_t (*Open)(void (*)(int32_t,uint32_t),const char *,uint32_t);
        Open create=(Open)(uintptr_t)RD32(BB.driver+LOG_FS_DRIVER_OPEN);
        if (!create || !allowed() || gfxp_log_pending()) {
            bb_release(); bb_stop(BB_STALL); return;
        }
        bb_begin(LOG_OPEN);
        BB.fh=create(bb_reply,BB.path,LOG_FS_MODE_CREATE_WRITE);
    } else {
        bb_begin(LOG_OPEN);
        BB.fh=FS_OPEN(bb_reply,BB.phase==BB_MARK?bb_flag:BB.path,0u);
    }
}
static void bb_opened(int32_t status,uint32_t aux) {
    const uint32_t phase=BB.phase;
    if (status) {
        if (phase==BB_SCAN) {
            uint32_t absent=BB.fh && status==MISSING;
            bb_release();
            if (absent) bb_scanned(0u);
            else bb_stop(BB_DIRECTORY);
            return;
        }
        /* No other error implies absence. Two independent misses are required.
         * Hold CARD_TAKE across final confirmation and the fresh create. */
        if (BB.fh && status==MISSING && (phase==BB_PROBE || phase==BB_CONFIRM)) {
            if (phase==BB_PROBE) { bb_release(); BB.phase=BB_CONFIRM; return; }
            if (ms()-BB.answer>=TURN_MS) {
                bb_release();
                if (++BB.restarts>2u) bb_stop(BB_TIME);
                else BB.phase=BB_MARK; /* fresh opt-in and both probes */
                return;
            }
            if (!log_quiet() || !log_places() || gfxp_log_pending()) {
                bb_release(); BB.phase=BB_MARK; return;
            }
            BB.phase=BB_CREATE;
            bb_submit();
            return;
        }
        uint32_t absent=phase==BB_MARK && status==MISSING && BB.fh;
        bb_release(); bb_stop(absent?BB_DISABLED:(phase==BB_MARK?BB_FLAG:BB_IO));
        return;
    }
    if (!BB.fh || (phase!=BB_CREATE && aux!=BB.fh)) { bb_ambiguous(); return; }
    if (phase==BB_SCAN) { bb_close(); return; }
    if (phase==BB_PROBE || phase==BB_CONFIRM) {
        BB.error=BB_COLLISION; bb_close(); return;
    }
    /* The lamp may be on due to our own open. The shooting and mode gates
     * remain mandatory. A request that interrupted a create leaves it empty. */
    if (!allowed() || RD8(0x03381591u) || !UI_FREE()) {
        if (phase==BB_CREATE) BB.phase=BB_EMPTY;
        BB.error=BB_STALL; bb_close(); return;
    }
    if (phase==BB_CREATE) {
        pro_hwlut_dcache_clean_range(BB_OUT,BB.used,0);
        typedef int32_t (*Write)(void (*)(int32_t,uint32_t),uint32_t,uint32_t,const void *);
        if (!allowed() || RD8(0x03381591u) || !UI_FREE()) {
            BB.phase=BB_EMPTY; BB.error=BB_STALL; bb_close(); return;
        }
        bb_begin(LOG_WRITE);
        (void)((Write)(uintptr_t)LOG_FW_FS_WRITE)(bb_reply,BB.fh,BB.used,BB_OUT);
    } else {
        uint32_t n=phase==BB_MARK?sizeof bb_enable:phase==BB_TAIL?BB_FILE_BYTES+1u:BB.used+1u;
        pro_hwlut_dcache_clean_inv_range(log_readback,LOG_BYTES,0);
        if (!allowed() || RD8(0x03381591u) || !UI_FREE()) {
            BB.error=BB_STALL; bb_close(); return;
        }
        bb_begin(LOG_READ);
        FS_READ(bb_reply,BB.fh,n,log_readback);
    }
}
static void bb_read(int32_t status,uint32_t n) {
    pro_hwlut_dcache_clean_inv_range(log_readback,LOG_BYTES,0);
    if (BB.phase==BB_TAIL) {
        /* Only a recognized prefix or a cut-off empty page is recoverable.
         * An unrelated file with our name remains untouched and stops BB. */
        if (status && !(status==AT_END && !n)) BB.error=BB_IO;
        else {
            uint32_t prefix=n<sizeof bb_header-1u?n:sizeof bb_header-1u;
            for (uint32_t i=0;i<prefix;++i) if (bb_header[i]!=log_readback[i]) BB.error=BB_UNKNOWN;
            if (!BB.error) BB.prior=bb_prior(n);
        }
    } else {
        uint32_t flag=BB.phase==BB_MARK;
        const char *expected=flag?bb_enable:BB_OUT;
        uint32_t len=flag?sizeof bb_enable-1u:BB.used,ok=!status && n==len;
        for (uint32_t i=0;ok && i<len;++i) ok=log_readback[i]==expected[i];
        if (!ok) BB.error=flag?BB_FLAG:BB_INCOMPLETE;
    }
    bb_close();
}
static void bb_closed(int32_t status) {
    if (status) { bb_ambiguous(); return; }
    bb_release();
    if (BB.error==BB_STALL && BB.phase!=BB_CREATE && ++BB.restarts<=2u) {
        /* Timely successful close, no WRITE issued. Never reopen the empty
         * file. Charge all creations against the same session budget.
         * Reuse the original retry cap and limit empty files per boot. */
        if (BB.phase==BB_EMPTY) {
            uint32_t used=BB.number-BB.old;
            if (BB.number>=BB_LIMIT || used>=BB_SESSION_CAP) { bb_stop(BB_NO_ROOM); return; }
            if (used-BB_GET(gfxp_bb_written)>=8u) { bb_stop(BB_STALL); return; }
            ++BB.number;
            if (!BB.seq) {
                BB.session=BB.number;
                gfxp_bb_prior=BB.prior=GFXP_BB_PRIOR_UNKNOWN;
            }
            bb_name(BB.number);
            /* Keep seq/tail intact. The next quiet turn must re-read the
             * marker, probe twice, and serialize from the unchanged FIFO. */
        }
        if (BB.phase!=BB_VERIFY && BB.phase!=BB_TAIL) BB.phase=BB_MARK;
        return;
    }
    if (BB.error) { bb_stop(BB.error); return; }
    if (BB.phase==BB_SCAN) bb_scanned(1u);
    else if (BB.phase==BB_MARK) BB.phase=BB.session?BB_PROBE:BB_SCAN;
    else if (BB.phase==BB_TAIL) bb_next_block();
    else if (BB.phase==BB_CREATE) BB.phase=BB_VERIFY;
    else if (BB.phase==BB_VERIFY) {
        BB_PUT(BB.tail,BB.tail+BB.events);
        BB.seq+=BB.count;
        uint32_t written=BB_GET(gfxp_bb_written)+1u;
        gfxp_bb_session=BB.session;
        /* A verified full diagnostic page can arm one short follow-up.
         * Never form a chain of short windows under a sustained burst. */
        uint32_t now=ms();
        BB.follow=BB.count==BB_BATCH && BB.diagnostic && BB.last_kind!=GFXP_BB_POWER_REQ &&
                  (!BB.follow || now-BB.last>=BB_WINDOW_MS);
        BB.last=now; BB.phase=BB_IDLE; BB.restarts=BB.checks=0u;
        if (BB.number==BB_LIMIT || BB.number-BB.old>=BB_SESSION_CAP) bb_stop(BB_NO_ROOM);
        else { ++BB.number; bb_name(BB.number); }
        BB_PUT(gfxp_bb_written,written);
        dx_first(DX_BB,0u);
        dx_state(DX_IO,0u);
    }
}
static void bb_advance(void) {
    if (!BB_GET(BB.answered)) {
        if (!bb_drive()) { bb_ambiguous(); return; }
        if (ms()-BB.started<LOG_IO_MS) return;
        if (!BB_GET(BB.answered)) { bb_ambiguous(); return; }
    }
    int32_t status=BB.status;
    uint32_t n=BB.aux, late=BB.answer-BB.started>=LOG_IO_MS;
    if (BB.phase==BB_SCAN) BB.scan_cost+=BB.answer-BB.started;
    if (BB.op==LOG_CLOSE) {
        if (late) BB.error=BB_TIME;
        bb_closed(status);
        return;
    }
    if (!bb_drive()) { bb_ambiguous(); return; }
    if (late) {
        if (BB.op==LOG_OPEN && status) { bb_release(); bb_stop(BB_TIME); return; }
        if (!BB.fh || (BB.op==LOG_OPEN && BB.phase!=BB_CREATE && n!=BB.fh)) {
            bb_ambiguous(); return;
        }
        BB.error=BB_TIME; bb_close(); return;
    }
    if (BB.op==LOG_OPEN) bb_opened(status,n);
    else if (BB.op==LOG_READ) bb_read(status,n);
    else if (BB.op==LOG_WRITE) {
        if (status) BB.error=BB_IO;
        bb_close();
    }
}

/* A failed open can still light the access lamp. Previously, a lamp that
 * cleared one tick after a missing-name reply restarted the whole GP search
 * on every probe. Let the same task sleep for one tick inside the original
 * freshness deadline. After yielding, require a new, quiet negative lookup
 * under the same reservation. Allow at most two renewals, then drop the GP
 * batch or stop BB. Never create using a pre-pause answer. */
static uint32_t bb_settle_lamp(void) {
    uint32_t photo=!BB_GET(GP.retired) && GP.op==LOG_OPEN && GP.active==LOG_CONFIRM;
    uint32_t trace=!BB_GET(BB.retired) && BB.op==LOG_OPEN && BB.phase==BB_CONFIRM;
    if (!(photo || trace)) { BB.settle=BB.renewed=0u; return 0u; }
    if (!(photo?BB_GET(GP.answered):BB_GET(BB.answered))) return 0u;
    uint32_t stamp=photo?GP.answered_ms:BB.answer;
    if ((photo?(GP.fh && GP.status==MISSING):(BB.fh && BB.status==MISSING)) &&
        stamp-(photo?GP.since:BB.started)<LOG_IO_MS && ms()-stamp<TURN_MS &&
        !CARD_STUCK && !RD8(0x03381591u) && allowed() && UI_FREE() && log_places() &&
        (photo?log_drive():(!gfxp_log_pending() && bb_drive()))) {
        if (!BB_GET(g_pro_card_taken)) {
            if (photo) log_ambiguous(LOG_FAULT); else bb_ambiguous();
            return 1u;
        }
        if (!CARD_FREE()) {
            if (ms()-stamp<TURN_MS-10u) { BB.settle=1u; return 1u; }
        } else if (BB.settle) {
            BB.settle=0u;
            if (++BB.renewed>2u) {
                BB.renewed=0u;
                if (photo) { log_release(); log_finish(LOG_BUSY); }
                else { bb_release(); bb_stop(BB_STALL); }
                return 1u;
            }
            if (photo) log_open(); else bb_submit();
            return 1u;
        }
    }
    BB.settle=BB.renewed=0u;
    return 0u;
}
/* Revisit an unverified VIDEO after a mode pause. No polling of
 * the recorder and no card call outside the normal checked service. */
static PRO_ROOM_CODE uint32_t bb_movie_ready(void) {
    /* allowed() rejects MOVIE switch in mode 3, active clips, recording
     * screen and shutdown. CARD_FREE() includes lamp and UI_FREE(). */
    return BB_GET(bb_movie_head)-BB.tail-1u<BB_CAP &&
           RD8(PRO_SS_FW_UI_MODE_ADDR)==3u && !RD8(0x01cbfc9bu) &&
           !RD8(0x03381591u) && allowed() && CARD_FREE();
}
static uint32_t gfxp_bb_wait(uint32_t wait) {
    wait=gfxp_log_wait(wait);
    if (BB.settle) return wait<10u?wait:10u;
    if (BB_GET(BB.retired)) return wait;
    uint32_t bound=LOG_IDLE_MS;
    if (BB.op || (BB.phase && !BB.paused)) bound=TURN_MS;
    else if (BB.paused) {
        /* A short lamp/shooting pause can otherwise hide a complete safe
         * interval. Back off after two seconds. USB and mode/power pauses
         * use the ordinary idle bound. No queued events, no extra polling. */
        if (BB.paused==2u && BB_GET(BB.head)!=BB.tail)
            bound=ms()-BB.busy_at<BB_WINDOW_MS ? BB_FOLLOW_MS : 1000u;
    } else if (BB.session) {
        uint32_t elapsed=ms()-BB.last;
        /* Producers never wake this task. Look briefly even for a result
         * that arrives just after a full page has finished verification. */
        if (BB.follow && elapsed<BB_WINDOW_MS) bound=BB_FOLLOW_MS;
        else if (BB_GET(BB.head)!=BB.tail)
            bound=elapsed<BB_WINDOW_MS ? BB_WINDOW_MS-elapsed : TURN_MS;
    }
    if (bound>500u && bb_movie_ready()) bound=500u;
    return wait<bound?wait:bound;
}
static void gfxp_bb_work(void) {
    if (bb_settle_lamp()) return;
    /* Drain a single pending transaction first. Never pass a live handle
     * to another logger or perform another search while a lookup is active. */
    if (!BB_GET(BB.retired) && BB.op) { bb_advance(); return; }
    if (BB_GET(gfxp_bb_final)) {
        if (!BB_GET(BB.retired)) bb_stop(BB_POWER);
        if (!BB_GET(GP.retired)) {
            if (GP.op) log_advance(); /* close only, allowed() rejects new I/O */
            else log_retire(LOG_DISABLED);
        }
        return;
    }
    uint32_t preempt=(!BB_GET(GP.retired) && GP.op) || gfxp_log_pending();
    for (uint32_t k=0u;k<PRO_CARD_KINDS;++k)
        if (s_ask[k].want && s_ask[k].want!=s_ask[k].done) preempt=1u;
    gfxp_log_work(); /* LUT, then the original 0.08.00 GP producer */
    if (BB_GET(BB.retired)) return;
    if (CARD_STUCK || s_io.busy) { bb_stop(BB_QUARANTINE); return; }
    if (preempt || gfxp_log_pending() || (!BB_GET(GP.retired) && GP.op)) return;
    if (BB.driver && !bb_drive()) { bb_stop(BB_CARD); return; }
    if (!BB.began) { BB.began=1u; BB.last=ms(); }
    uint32_t elapsed=ms()-BB.last;
    if (!BB.phase) {
        if (elapsed<BB_WINDOW_MS) {
            /* After return to STILL only. Keep ordinary priority, opt-in,
             * quiet checks, power stops and the full FIFO verification. */
            if (!BB.follow && BB.session && elapsed>=BB_FOLLOW_MS &&
                bb_movie_ready() && bb_queue[BB.tail%BB_CAP].kind>GFXP_BB_EXIT_STAGE)
                BB.follow=1u;
            if (!BB.follow || elapsed<BB_FOLLOW_MS || BB_GET(BB.head)==BB.tail) return;
            /* A power notification alone must never expedite a page. */
            if (bb_queue[BB.tail%BB_CAP].kind<=GFXP_BB_EXIT_STAGE) return;
        }
        if (BB.session && BB_GET(BB.head)==BB.tail &&
            (elapsed<BB_HEARTBEAT_MS || BB.last_kind==GFXP_BB_POWER_REQ)) return;
        BB.phase=BB_MARK;
    }
    if (!log_quiet() || (BB.phase==BB_MARK && BB.restarts && !UI_FREE())) {
        if (!BB.paused) BB.busy_at=ms();
        BB.paused=(!allowed() || RD8(0x03381591u)) ? 1u : 2u;
        BB.waiting=0u;
        if (BB.paused==1u || !UI_FREE()) bb_abort_scan();
        if (BB.phase==BB_PROBE || BB.phase==BB_CONFIRM) BB.phase=BB_MARK;
        return;
    }
    BB.paused=0u;
    if (!BB.waiting) { BB.waiting=1u; BB.busy_at=ms(); }
    if (ms()-BB.busy_at>=LOG_BUSY_MS) {
        bb_stop(BB_STALL); return;
    }
    if (!log_places() || !bb_drive()) return;
    if (!CARD_TAKE()) { dx_busy(6u); return; }
    BB.waiting=0u;
    if (BB.phase==BB_CONFIRM) {
        bb_prepare();
        if (!BB.used || BB.used>BB_FILE_BYTES) { bb_release(); bb_stop(BB_INCOMPLETE); return; }
    }
    bb_submit();
}
#undef BB_OUT
#undef BB
#undef GP
#undef BB_GET
#undef BB_PUT
#undef BB_CLOSED
#undef BB_PREFIX
#undef BB_ORIGIN
#endif
