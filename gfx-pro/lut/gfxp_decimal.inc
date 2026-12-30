/* SPDX-License-Identifier: GPL-2.0-only
 * Bounded, fixed point conversion. Apply the exponent before clamping.
 * Six significant digits and 32-bit arithmetic are enough for Q16 -> U12.
 * Keep the original signed range and the existing downstream gamut clamp. */
static int parse_cube_q16(const char **pp, int32_t *out_q16) {
    const char *p = *pp;
    uint32_t n = 0, digit = 0, dot = 0;
    int32_t power = 0;
    while (*p == ' ' || *p == '\t') ++p;
    int neg = *p == '-';
    if (neg || *p == '+') ++p;
    for (;;) {
        if (*p == '.' && !dot) {
            dot = 1;
        } else if (*p >= '0' && *p <= '9') {
            digit = 1;
            if (n < 100000u) {
                n = n*10u + (uint32_t)(*p-'0');
                if (dot) --power;
            } else if (!dot) ++power;
        } else break;
        ++p;
    }
    if (!digit) return 0;
    if (*p == 'e' || *p == 'E') {
        ++p;
        int minus = *p == '-';
        if (minus || *p == '+') ++p;
        if (*p < '0' || *p > '9') return 0;
        int32_t exp = 0;
        while (*p >= '0' && *p <= '9') {
            exp = exp*10 + (*p++ - '0');
            if (exp > 308) return 0;
        }
        power += minus ? -exp : exp;
    }
    if (*p && *p!=' ' && *p!='\t' && *p!='#') return 0;
    /* Normalize to millionths. Multiplication stops before uint32 overflow.
     * The only supported input domain is [0,1]; reject other bounds upstream. */
    power += 6;
    if (power < -5) n = 0;
    while (n && power < 0) { n /= 10u; ++power; }
    while (n && power > 0 && n < 16000000u) { n *= 10u; --power; }
    if (n > 16000000u) n = 16000000u;
    uint32_t whole = n / 1000000u;
    n -= whole * 1000000u;
    uint32_t frac = ((n/100u)*65536u + ((n%100u)*65536u+50u)/100u + 5000u)/10000u;
    int32_t q = (int32_t)((whole<<16) + frac);
    *out_q16 = neg ? -q : q;
    *pp = p;
    return 1;
}

static int gfxp_end_of_value(const char *p) {
    while (*p == ' ' || *p == '\t') ++p;
    return !*p || *p == '#';
}

