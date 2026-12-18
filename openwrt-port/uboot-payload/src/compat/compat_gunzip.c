/* compat_gunzip.c — 自包含 gzip/DEFLATE 解压器（puff 算法系，公开域经典法）。
 * 供 vendor misc.c 的 gunzip_and_send（CONFIG_GZIP）：浏览器不带 Accept-Encoding
 * 时把 gzip fsdata 原地解压后发送。签名=U-Boot lib/zlib/gunzip()。 */
#include <common.h>

#define GZIP_MAGIC 0x8b1f

typedef struct {
    const unsigned char *in;
    unsigned int incnt, inlen;
    unsigned long bitbuf;
    int bitcnt;
    unsigned char *out;
    unsigned int outcnt, outlen;
} gz_state;

static int gz_bits(gz_state *s, int need) {
    unsigned long val = s->bitbuf;
    while (s->bitcnt < need) {
        if (s->incnt >= s->inlen) return -1;
        val |= (unsigned long)s->in[s->incnt++] << s->bitcnt;
        s->bitcnt += 8;
    }
    s->bitbuf = val >> need;
    s->bitcnt -= need;
    return (int)(val & ((1UL << need) - 1));
}

/* ---- canonical Huffman（puff 式） ---- */
typedef struct { short count[16]; short symbol[288]; } gz_huff;

static int gz_huff_build(gz_huff *h, const unsigned char *len, int n) {
    int sym, offs[16], left;
    for (sym = 0; sym < 16; sym++) h->count[sym] = 0;
    for (sym = 0; sym < n; sym++) h->count[len[sym]]++;
    if (h->count[0] == n) return 0;
    left = 1;
    for (sym = 1; sym < 16; sym++) {
        left <<= 1;
        left -= h->count[sym];
        if (left < 0) return -1;
    }
    offs[1] = 0;
    for (sym = 1; sym < 15; sym++) offs[sym + 1] = offs[sym] + h->count[sym];
    for (sym = 0; sym < n; sym++)
        if (len[sym]) h->symbol[offs[len[sym]]++] = (short)sym;
    return left;   /* 0=完备 */
}

static int gz_huff_dec(gz_state *s, const gz_huff *h) {
    int code = 0, first = 0, count = 0, index = 0, len;
    for (len = 1; len <= 15; len++) {
        int b = gz_bits(s, 1);
        if (b < 0) return -1;
        code |= b;
        count = h->count[len];
        if (code - first < count) return h->symbol[index + (code - first)];
        index += count;
        first = (first + count) << 1;
        code <<= 1;
    }
    return -1;
}

static const unsigned short gz_lenbase[29] = {
    3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258 };
static const unsigned char gz_lenextra[29] = {
    0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0 };
static const unsigned short gz_distbase[30] = {
    1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,
    6145,8193,12289,16385,24577 };
static const unsigned char gz_distextra[30] = {
    0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13 };
static const unsigned char gz_clorder[19] = {
    16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15 };

static int gz_block(gz_state *s, const gz_huff *lencode, const gz_huff *distcode) {
    for (;;) {
        int sym = gz_huff_dec(s, lencode);
        if (sym < 0) return -1;
        if (sym == 256) return 0;              /* EOB */
        if (sym < 256) {                       /* literal */
            if (s->outcnt >= s->outlen) return -1;
            s->out[s->outcnt++] = (unsigned char)sym;
        } else {                               /* match */
            unsigned int dist, len, i;
            sym -= 257;
            if (sym >= 29) return -1;
            len = gz_lenbase[sym];
            if (gz_lenextra[sym]) {
                int e = gz_bits(s, gz_lenextra[sym]);
                if (e < 0) return -1;
                len += (unsigned int)e;
            }
            sym = gz_huff_dec(s, distcode);
            if (sym < 0 || sym >= 30) return -1;
            dist = gz_distbase[sym];
            if (gz_distextra[sym]) {
                int e = gz_bits(s, gz_distextra[sym]);
                if (e < 0) return -1;
                dist += (unsigned int)e;
            }
            if (dist > s->outcnt) return -1;
            if (s->outcnt + len > s->outlen) return -1;
            for (i = 0; i < len; i++)
                s->out[s->outcnt + i] = s->out[s->outcnt - dist + i];
            s->outcnt += len;
        }
    }
}

static int gz_inflate(gz_state *s) {
    int last;
    do {
        int type;
        last = gz_bits(s, 1);
        type = gz_bits(s, 2);
        if (last < 0 || type < 0) return -1;
        if (type == 0) {                       /* stored */
            unsigned int len;
            s->bitbuf = 0; s->bitcnt = 0;
            if (s->incnt + 4 > s->inlen) return -1;
            len = s->in[s->incnt] | ((unsigned int)s->in[s->incnt + 1] << 8);
            s->incnt += 4;
            if (s->incnt + len > s->inlen || s->outcnt + len > s->outlen) return -1;
            memcpy(s->out + s->outcnt, s->in + s->incnt, len);
            s->outcnt += len; s->incnt += len;
        } else if (type == 1 || type == 2) {
            gz_huff lencode, distcode;
            unsigned char lengths[320];
            int nlen, ndist, ncode, sym;
            if (type == 1) {
                int i;
                for (i = 0; i <= 143; i++) lengths[i] = 8;
                for (; i <= 255; i++) lengths[i] = 9;
                for (; i <= 279; i++) lengths[i] = 7;
                for (; i <= 287; i++) lengths[i] = 8;
                gz_huff_build(&lencode, lengths, 288);
                for (i = 0; i < 32; i++) lengths[i] = 5;
                gz_huff_build(&distcode, lengths, 32);
            } else {
                gz_huff clcode;
                int i;
                nlen = gz_bits(s, 5) + 257;
                ndist = gz_bits(s, 5) + 1;
                ncode = gz_bits(s, 4) + 4;
                if (nlen > 286 || ndist > 30 || ncode > 19) return -1;
                for (i = 0; i < ncode; i++) lengths[gz_clorder[i]] = (unsigned char)gz_bits(s, 3);
                for (; i < 19; i++) lengths[gz_clorder[i]] = 0;
                if (gz_huff_build(&clcode, lengths, 19)) return -1;
                i = 0;
                while (i < nlen + ndist) {
                    sym = gz_huff_dec(s, &clcode);
                    if (sym < 0) return -1;
                    if (sym < 16) lengths[i++] = (unsigned char)sym;
                    else {
                        int len = 0, rep;
                        if (sym == 16) {
                            if (i == 0) return -1;
                            len = lengths[i - 1];
                            rep = 3 + gz_bits(s, 2);
                        } else if (sym == 17) rep = 3 + gz_bits(s, 3);
                        else rep = 11 + gz_bits(s, 7);
                        if (i + rep > nlen + ndist) return -1;
                        while (rep--) lengths[i++] = (unsigned char)len;
                    }
                }
                if (lengths[256] == 0) return -1;
                gz_huff_build(&lencode, lengths, nlen);
                gz_huff_build(&distcode, lengths + nlen, ndist);
            }
            if (gz_block(s, &lencode, &distcode)) return -1;
        } else return -1;
    } while (!last);
    return 0;
}

/* ---- U-Boot 签名入口 ---- */
int gunzip(void *dst, int dstlen, unsigned char *src, unsigned long *lenp) {
    gz_state s;
    unsigned int total;
    if (!dst || !src || dstlen <= 0) return -1;
    total = lenp ? (unsigned int)*lenp : 0x7fffffff;
    memset(&s, 0, sizeof(s));
    s.in = src; s.inlen = total;
    s.out = (unsigned char *)dst; s.outlen = (unsigned int)dstlen;
    /* gzip 头 */
    if (total < 10 || (src[0] | (src[1] << 8)) != GZIP_MAGIC || src[2] != 8) return -1;
    s.incnt = 10;
    {
        int flg = src[3];
        if (flg & 4) { int x;
            if (s.incnt + 2 > total) return -1;
            x = src[s.incnt] | (src[s.incnt + 1] << 8);
            s.incnt += 2 + (unsigned int)x; }
        if (flg & 8) { while (s.incnt < total && src[s.incnt]) s.incnt++; s.incnt++; }
        if (flg & 16) { while (s.incnt < total && src[s.incnt]) s.incnt++; s.incnt++; }
        if (flg & 2) s.incnt += 2;
        if (s.incnt >= total) return -1;
    }
    if (gz_inflate(&s)) return -1;
    if (lenp) *lenp = (unsigned long)s.outcnt;
    return 0;
}
