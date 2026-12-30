/* GFX PRO 0.26.00. Only the personal menu's display strings are translated.
 * Read the currently loaded I.Q. language, not a persistent setting.
 * docs/MENU_TEXT.md and tools/trace_menu_text.py:message, single-line form. */
#if defined(__arm__)
static unsigned ui26_word(unsigned key, uint16_t want)
{
    const uintptr_t base=0x008a0000u, size=0x40000u;
    const volatile uint8_t *e=(const volatile uint8_t *)(base+key*8u);
    if (e[2]!=1u) return 0;
    uintptr_t rec=*(const volatile uint32_t *)(e+4);
    if ((rec&3u) || rec-base>size-12u) return 0;
    uintptr_t txt=*(const volatile uint32_t *)rec;
    if ((txt&1u) || txt-base>size-16u) return 0;
    const volatile uint16_t *s=(const volatile uint16_t *)txt;
    for (unsigned i=0; i<8u; ++i) {
        uint16_t ch=s[i];
        if (ch!=' ' && ch!=0x3000u) return ch==want;
    }
    return 0;
}

static unsigned ui26_chinese(void)
{
    unsigned v=__atomic_load_n(ui25_settings,__ATOMIC_RELAXED);
    if (v!=2u) return v==1u;
    return (ui26_word(0x427u,u'关') || ui26_word(0x429u,u'关')) &&
           (ui26_word(0x426u,u'开') || ui26_word(0x428u,u'开') ||
            ui26_word(0x428u,u'打') || ui26_word(0x428u,u'启'));
}

/* The English registers stay in place for diagnostic snapshots, menu
 * guards and delayed readers. Never write a shared temporary translation. */
static const struct { const char *en; const uint16_t *zh; } ui26_fx[] = {
    {"FX WAIT",u"等待拍摄"}, {"FX WORKING",u"正在处理"}, {"FX RENDERED",u"处理完成"},
    {"FX NO LIGHT",u"无高光"}, {"FX STOCK ERROR",u"原厂处理错误"},
    {"FX UNSUPPORTED",u"不支持"}, {"FX BUSY",u"处理中"}, {"FX NO WINDOW",u"无处理窗口"},
    {"FX NO DATE",u"缺日期"}, {"FX STOPPED",u"处理停止"}, {"FX PARTIAL",u"部分完成"},
    {"FX DATE ONLY",u"仅日期"}, {"FX CHECK ORDER",u"检查顺序"}, {"FX NO CHANGE",u"未变化"},
    {"FX DATE SKIP",u"跳过日期"}, {"FX CHECK LOG",u"查看日志"}, {"FX WAIT / PHOTO",u"等待拍摄"},
    {"READY",u"就绪"}, {"MISSING",u"缺文件"}, {"SIZE",u"尺寸错"}, {"FORMAT",u"格式错"},
    {"IO ERR",u"读写错"}, {"BUSY",u"忙"}, {"WAIT",u"等待"}, {"WAITING",u"等待"},
    {"TAG ON",u"角标开"}, {"TAG OFF",u"角标关"}, {"IMG OFF",u"已关闭"},
    {"LIVE FX OFF",u"实时效果关"}, {"LIVE ON NO FX",u"实时开 无效果"},
    {"CLARITY -1  JPG",u"清晰度-1 JPG"}
};

static unsigned ui26_starts(const char *s, const char *p)
{
    while (*p) if (*p++!=*s++) return 0;
    return 1;
}

static const uint16_t *ui26_status(const char *s,unsigned start,unsigned end)
{
    for (unsigned i=start;i<end;++i) {
        const char *p=ui26_fx[i].en;
        unsigned j=0;
        while (p[j] && p[j]==s[j]) ++j;
        if (p[j]) continue;
        while (s[j]==' ') ++j;
        if (!s[j]) return ui26_fx[i].zh;
    }
    return 0;
}

typedef struct { uint16_t *d; unsigned n,w; } Ui26;
static void ui26_char(Ui26 *b,uint16_t c)
{
    if (b->n>=16u) return;
    if (b->d) b->d[b->n]=c;
    ++b->n;
    b->w+=c>127u ? 36u : c==' ' ? 12u : 24u;
}
static void ui26_wordout(Ui26 *b,const uint16_t *s)
{
    while (s && *s) ui26_char(b,*s++);
}
static void ui26_part(Ui26 *b,const char *s,unsigned n)
{
    while (n-- && *s) ui26_char(b,(uint8_t)*s++);
}

static void ui26_diag(Ui26 *b, const char *s,unsigned row)
{
    if (row==0u) {
        if (ui26_starts(s,"OFF ")) ui26_wordout(b,u"关");
        else if (ui26_starts(s,"LOOK")) ui26_wordout(b,u"选择");
        else if (ui26_starts(s,"DISP")) ui26_wordout(b,u"显示");
        else if (ui26_starts(s,"BOTH")) ui26_wordout(b,u"双路");
        else if (ui26_starts(s,"NAT ")) ui26_wordout(b,u"原厂");
        else ui26_part(b,s,4);
        ui26_part(b,s+4,7);
        if (ui26_starts(s+11,"NONE")) ui26_wordout(b,u"无");
        else if (ui26_starts(s+11,"USER")) ui26_wordout(b,u"用户");
        else ui26_part(b,s+11,4);
    } else if (row==24u && ui26_starts(s+12,"OFF")) {
        ui26_part(b,s,11); ui26_wordout(b,u"关");
    } else if (row==48u && ui26_starts(s+8,"REQ")) {
        ui26_part(b,s,8); ui26_wordout(b,u"待"); ui26_part(b,s+11,4);
    } else if (row==72u && ui26_starts(s+4,"WORK")) {
        ui26_part(b,s,4); ui26_wordout(b,u"后台"); ui26_part(b,s+8,7);
    } else if (row==96u && ui26_starts(s,"1ERR") && ui26_starts(s+9,"BERR")) {
        ui26_wordout(b,u"首错"); ui26_part(b,s+4,5); ui26_wordout(b,u"日志错"); ui26_part(b,s+13,2);
    } else if (row==120u && ui26_starts(s,"GE")) {
        ui26_wordout(b,u"照错"); ui26_part(b,s+2,8); ui26_wordout(b,u"因"); ui26_part(b,s+13,2);
    } else if (row==167u && ui26_starts(s,"BB ")) {
        static const char *const tag[]={"WAIT","SAVE","OFF ","FULL","ERR ","STOP","RAM "};
        static const uint16_t *const name[]={u"等待",u"已存",u"关闭",u"已满",u"出错",u"停写",u"内存"};
        unsigned i=0;
        while (i<7u && !ui26_starts(s+3,tag[i])) ++i;
        ui26_wordout(b,u"黑匣");
        if (i<7u) ui26_wordout(b,name[i]); else ui26_part(b,s+3,4);
        ui26_part(b,s+7,8);
    } else if (row==183u) {
        if (ui26_starts(s,"DEV MODE")) ui26_wordout(b,u"预览");
        else if (ui26_starts(s,"D ")) { ui26_wordout(b,u"等待"); ui26_part(b,s+2,3); ui26_wordout(b,u"毫秒"); }
        else return;
        ui26_part(b,s+8,7);
    }
}

static void ui26_report(Ui26 *b,const char *s,unsigned row)
{
    if (!row) ui26_wordout(b,ui26_status(s,0,17));
    else if (row==16 && ui26_starts(s,"DATE ")) {
        ui26_wordout(b,u"日期"); ui26_part(b,s+5,8);
        ui26_wordout(b,s[14]=='M'?u"手":u"自");
    } else if (row==32 && s[0]=='H' && s[3]=='B') {
        ui26_wordout(b,u"红"); ui26_char(b,s[1]);
        ui26_wordout(b,u" 泛"); ui26_char(b,s[4]);
        ui26_wordout(b,u" 日");
        if (ui26_starts(s+6,"DATE")) { ui26_char(b,s[10]); ui26_wordout(b,u" 设置"); }
        else { ui26_char(b,s[7]); ui26_wordout(b,u" 上次"); ui26_part(b,s+13,2); }
    } else if (row==48 && ui26_starts(s,"WALL")) {
        const uint16_t *text=ui26_status(s+8,17,28);
        if (text) { ui26_wordout(b,u"壁纸"); ui26_part(b,s+4,3); ui26_wordout(b,text); }
    } else if (row==64) {
        if (ui26_starts(s,"LIVE FX ON ")) { ui26_wordout(b,u"实时开 "); ui26_part(b,s+11,2); }
        else ui26_wordout(b,ui26_status(s,28,31));
    }
}

/* A zero return asks the existing font hook for the unchanged English
 * fallback. A null dst is a measurement call. */
unsigned gfxp_ui26_text(const char *s, uint16_t *dst)
{
    uintptr_t off=(uintptr_t)s-(uintptr_t)g_menu_str_pool;
    if (off>=sizeof(g_menu_str_pool)) return 0;
    unsigned zh=ui26_chinese();
    unsigned marker=0;
    if ((*s=='*' || *s=='-') && off+16u<=sizeof(g_menu_str_pool)) {
        for (unsigned row=12;row<16;row++) {
            const uint16_t *pr=g_ui25_menu+17u*4u+row*24u+4u;
            if ((uintptr_t)s==(pr[0]|((uint32_t)pr[1]<<16))) {
                marker=row;
                break;
            }
        }
    }
    if (!zh && !marker) return 0;
    const uint16_t *p=zh ? gfxp_ui25_lookup(s) : 0;
    if (p || marker) {
        if (!p && !dst) return 0; /* use the original Latin advance table */
        unsigned n=p?p[0]:0u, w=p?p[1]*12u:0u;
        if (p) {
            if (dst) for (unsigned i=0;i<n;i++) dst[i]=p[i+2];
        } else {
            while (n<16u && s[n]) { if (dst) dst[n]=s[n]; w+=s[n]==' '?12u:24u; ++n; }
        }
        if (dst) {
            if (marker) {
                unsigned on=(marker&1u)==(marker<14u ? zh :
                    !!gfx_pro_native_menus_get_touch_menu());
                dst[0]=on?'*':'-';
            }
            dst[n]=0;
        }
        return (w<<8)|n;
    }
    const volatile uint16_t *end=(const volatile uint16_t *)(g_gfxp_tables+GP_BYTES);
    Ui26 b={dst,0,0};
    unsigned diag=end[-1], fx=end[-2], auto_off=end[-3];
    if (off+15u<=sizeof(g_menu_str_pool) && ui26_starts(s,"Y25 SKY BLOCKS") && !s[14])
        ui26_wordout(&b,u"Y25 蓝天建筑");
    else if (off+7u<=sizeof(g_menu_str_pool) && ui26_starts(s,"DIRECT") && !s[6])
        ui26_wordout(&b,u"直拍");
    else if (off+13u<=sizeof(g_menu_str_pool) && ui26_starts(s,"TAP / DIRECT") && !s[12])
        ui26_wordout(&b,u"单击直拍");
    else if (off+16u<=sizeof(g_menu_str_pool) && fx && off-fx<80u && !((off-fx)&15u) && !s[15])
        ui26_report(&b,s,off-fx);
    else if (off+16u<=sizeof(g_menu_str_pool) && diag && off-diag-8u<184u && !s[15])
        ui26_diag(&b,s,off-diag-8u);
    else if (auto_off && off==auto_off && off+14u<=sizeof(g_menu_str_pool) && ui26_starts(s,"XMP AUTO ")) {
        ui26_wordout(&b,u"XMP 自动 "); ui26_part(&b,s+9,4);
    } else if (diag && off+13u==diag && ui26_starts(s,"DIAG ")) {
        ui26_wordout(&b,u"诊断 "); ui26_part(&b,s+5,7);
    }
    if (!b.n || b.n>15u) return 0;
    if (dst) dst[b.n]=0;
    return (b.w<<8)|b.n;
}
#endif
