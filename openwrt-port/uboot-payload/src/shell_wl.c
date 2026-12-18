/* shell_wl.c — M4 白名单解释器 + webterm 外援实现 + MD5。
 * 白名单 v1：help/version/printenv/get/echo/status——全部自实现、输出走载荷
 * printf（call_func_capture 可捕获）。厂商输出不进捕获（陷阱④），故不放行
 * 任何依赖厂商 printf 的命令。写类命令（saveenv/setenv/reset/sf…）一律拒绝。 */
#include <common.h>
#include <command.h>
#include <environment.h>
#include <capture.h>
#include "shell_wl.h"

#define WL_MAX_LINE 256

/* ---- 白名单表（cmd_tbl_t 形：name@0/max@4/rep@8/cmd@12/usage@16/help@20）。
 * webterm /webterm/cmdlist 经 ll_entry 宏直接消费本表。 ---- */
cmd_tbl_t ubkk_wl_cmds[] = {
    { .name = "help",     .usage = "help — 列出白名单命令" },
    { .name = "version",  .usage = "version — 载荷与设备信息" },
    { .name = "printenv", .usage = "printenv — 环境变量列表(已存 blob+实时值)" },
    { .name = "get",      .usage = "get <name> — 读单个环境变量(实时)" },
    { .name = "echo",     .usage = "echo <text> — 回显文本" },
    { .name = "status",   .usage = "status — 载荷运行状态" },
};
const int ubkk_wl_count = (int)(sizeof(ubkk_wl_cmds) / sizeof(ubkk_wl_cmds[0]));

extern unsigned int crc32(unsigned int crc, const void *buf, unsigned int len);
extern u32 ubkk_ticks_now(void);
int ubkk_cap_suspend(void);
void ubkk_cap_resume(int o);

/* ---- 环境 blob 解析（env 分区双槽：0xF80000=A，0xFA0000=B）。
 * 2026-12-18 实机：fw_setenv 写后厂商报 "USE ENV0(flash address=0x00fa0000)"
 * ——活化槽动态化。策略：B（后写）非空优先，A 兜底；输出行注所用槽可诊断。
 * 布局宽容：前 4 字节非可打印则视为 crc 头跳过。值再经 VA_getenv 取实时。 */
static int env_parse_buf(unsigned char *buf, unsigned int len,
                         void (*cb)(const char *, const char *, void *), void *ctx) {
    unsigned char *p = buf, *end = buf + len;
    int n = 0;
    if (p + 4 < end && (p[0] < 0x20 || p[0] > 0x7e)) p += 4;
    while (p < end && *p) {
        unsigned char *eq = p, *v;
        char name[128];
        unsigned int nl;
        while (eq < end && *eq && *eq != '=') eq++;
        if (eq >= end || *eq != '=') break;
        nl = (unsigned int)(eq - p);
        if (!nl || nl >= sizeof(name)) break;
        memcpy(name, p, nl);
        name[nl] = 0;
        v = eq + 1;
        {
            const char *live = getenv(name);
            cb(name, live ? live : (const char *)v, ctx);
            n++;
        }
        p = v + strlen((const char *)v) + 1;
        if (p < end && *p == 0) break;
    }
    return n;
}

int ubkk_env_pairs(void (*cb)(const char *name, const char *val, void *ctx), void *ctx) {
    static unsigned char *blob;
    static int slot;   /* 0=A 1=B 2=none */
    unsigned int n = 0;

    if (!blob) {
        int cap_old;
        blob = malloc(131072);
        if (!blob) return 0;
        cap_old = ubkk_cap_suspend();   /* sf 输出不进捕获，防白名单自锁 */
        if (run_command("sf probe 0 0 0", 0)) { ubkk_cap_resume(cap_old); return 0; }
        {
            char cmd[64];
            snprintf(cmd, sizeof(cmd), "sf read %#x 0xF80000 0x10000", (int)(u32)blob);
            if (run_command(cmd, 0)) { ubkk_cap_resume(cap_old); return 0; }
            snprintf(cmd, sizeof(cmd), "sf read %#x 0xFA0000 0x10000", (int)(u32)(blob + 65536));
            if (run_command(cmd, 0)) { ubkk_cap_resume(cap_old); return 0; }
        }
        ubkk_cap_resume(cap_old);
    }
    /* B（后写活化槽）优先；空则 A 兜底 */
    n = (unsigned int)env_parse_buf(blob + 65536, 65536, cb, ctx);
    if (n) { slot = 1; return (int)n; }
    n = (unsigned int)env_parse_buf(blob, 65536, cb, ctx);
    if (n) { slot = 0; return (int)n; }
    slot = 2;
    return 0;
}

/* ---- 命令实现（输出走 printf→可捕获） ---- */
static void wl_env_cb(const char *name, const char *val, void *ctx) {
    (void)ctx;
    printf("%s=%s\n", name, val);
}

static int wl_help(void) {
    int i;
    printf("whitelisted commands:\n");
    for (i = 0; i < ubkk_wl_count; i++)
        printf("  %s\n", ubkk_wl_cmds[i].usage);
    return 0;
}

static int wl_version(void) {
    printf("uBootKit payload ubkk.bin (WIXFBR-131 port)\n");
    printf("chip: Beceem/Sequans SP260-class (probe %#x)\n", 0xBECE3520);
    printf("load: sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000\n");
    printf("ticks=%u\n", (int)ubkk_ticks_now());
    return 0;
}

static int wl_printenv(void) {
    int n = ubkk_env_pairs(wl_env_cb, 0);
    printf("(%d vars from env blob dual-slot 0xFA0000/0xF80000; live values via get)\n", n);
    return 0;
}

static int wl_get(const char *name) {
    const char *v;
    if (!name) { printf("usage: get <name>\n"); return 1; }
    v = getenv(name);
    if (v) printf("%s=%s\n", name, v);
    else printf("%s: (unset)\n", name);
    return 0;
}

static int wl_status(void) {
    printf("payload: running\n");
    printf("uptime ticks: %u\n", (int)ubkk_ticks_now());
    printf("whitelist: %d commands\n", ubkk_wl_count);
    return 0;
}

int shell_exec(const char *line) {
    char buf[WL_MAX_LINE];
    char *argv[6];
    int argc = 0, i;
    const char *s = line;

    while (*s == ' ' || *s == '\t') s++;
    strncpy(buf, s, sizeof(buf) - 1);
    buf[sizeof(buf) - 1] = 0;
    for (s = buf; *s && argc < 6;) {
        while (*s == ' ' || *s == '\t') s++;
        if (!*s) break;
        argv[argc++] = (char *)s;
        while (*s && *s != ' ' && *s != '\t') s++;
        if (*s) *(char *)s++ = 0;
    }
    if (!argc) return 0;

    for (i = 0; i < ubkk_wl_count; i++)
        if (!strcmp(argv[0], ubkk_wl_cmds[i].name)) break;
    if (i == ubkk_wl_count) {
        printf("'%s' not allowed — whitelisted: help version printenv get echo status\n",
               argv[0]);
        return 1;
    }
    if (!strcmp(argv[0], "help")) return wl_help();
    if (!strcmp(argv[0], "version")) return wl_version();
    if (!strcmp(argv[0], "printenv")) return wl_printenv();
    if (!strcmp(argv[0], "get")) return wl_get(argc > 1 ? argv[1] : 0);
    if (!strcmp(argv[0], "echo")) {
        for (i = 1; i < argc; i++) printf("%s%s", i > 1 ? " " : "", argv[i]);
        printf("\n");
        return 0;
    }
    return wl_status();
}

/* ================= webterm 外援（vendor webterm.c 引用） ================= */

/* cli_hush 重复旗标（nop 版：命令不可重复） */
#include <stdbool.h>
bool is_last_command_repeatable(void) { return false; }
void webterm_init_repeat_flag(void) {}
void webterm_repeat_last_command(bool repeat) { (void)repeat; }

/* json_escape：最小实现（引号/反斜杠/控制字符） */
void json_escape(const char *in, char *out, size_t outlen) {
    size_t n = 0;
    for (; *in && n + 7 < outlen; in++) {
        unsigned char c = (unsigned char)*in;
        if (c == '"' || c == '\\') { out[n++] = '\\'; out[n++] = (char)c; }
        else if (c < 0x20) n += (size_t)snprintf(out + n, outlen - n, "\\u%04x", c);
        else out[n++] = (char)c;
    }
    out[n] = 0;
}

/* set_file_info_env：上传窗 addr/size 记入环境（fileaddr/filesize） */
void set_file_info_env(unsigned long addr, unsigned long size) {
    char b[16];
    snprintf(b, sizeof(b), "%#lx", addr);
    setenv("fileaddr", b);
    snprintf(b, sizeof(b), "%#lx", size);
    setenv("filesize", b);
}

/* print_size：u-boot 显示助手（简化版） */
void print_size(unsigned long size, const char *suffix) {
    if (size >= 1048576UL)
        printf("%lu.%lu MiB%s", size / 1048576UL, (size % 1048576UL) * 10 / 1048576UL, suffix);
    else if (size >= 1024UL)
        printf("%lu.%lu KiB%s", size / 1024UL, (size % 1024UL) * 10 / 1024UL, suffix);
    else
        printf("%lu bytes%s", size, suffix);
}

/* fw_dec：Beceem 无厂商加密固件格式——返回 unknown（webterm 上传信息展示用） */
int check_fw_type(unsigned long addr, unsigned long size);
const char *fw_type_to_string(int t);
int check_fw_type(unsigned long addr, unsigned long size) {
    (void)addr; (void)size;
    return 0;
}
const char *fw_type_to_string(int t) {
    (void)t;
    return "unknown(Beceem)";
}

/* MD5（RFC1321 标准实现；G 函数=y&(x&z)|(y&~z)，与 kernel lib/crypto/md5.c 对拍定谳） */
typedef struct { unsigned int a, b, c, d, lo, hi; unsigned char buf[64]; } md5_ctx;
static const unsigned int md5_K[64] = {
    0xd76aa478,0xe8c7b756,0x242070db,0xc1bdceee,0xf57c0faf,0x4787c62a,0xa8304613,0xfd469501,
    0x698098d8,0x8b44f7af,0xffff5bb1,0x895cd7be,0x6b901122,0xfd987193,0xa679438e,0x49b40821,
    0xf61e2562,0xc040b340,0x265e5a51,0xe9b6c7aa,0xd62f105d,0x02441453,0xd8a1e681,0xe7d3fbc8,
    0x21e1cde6,0xc33707d6,0xf4d50d87,0x455a14ed,0xa9e3e905,0xfcefa3f8,0x676f02d9,0x8d2a4c8a,
    0xfffa3942,0x8771f681,0x6d9d6122,0xfde5380c,0xa4beea44,0x4bdecfa9,0xf6bb4b60,0xbebfbc70,
    0x289b7ec6,0xeaa127fa,0xd4ef3085,0x04881d05,0xd9d4d039,0xe6db99e5,0x1fa27cf8,0xc4ac5665,
    0xf4292244,0x432aff97,0xab9423a7,0xfc93a039,0x655b59c3,0x8f0ccc92,0xffeff47d,0x85845dd1,
    0x6fa87e4f,0xfe2ce6e0,0xa3014314,0x4e0811a1,0xf7537e82,0xbd3af235,0x2ad7d2bb,0xeb86d391 };
#define MD5_F(x,y,z) (((x)&(y))|((~(x))&(z)))
#define MD5_G(x,y,z) (((x)&(z))|((y)&(~(z))))
#define MD5_H(x,y,z) ((x)^(y)^(z))
#define MD5_I(x,y,z) ((y)^((x)|(~(z))))
#define MD5_ROT(x,n) (((x)<<(n))|((x)>>(32-(n))))
static const unsigned char md5_S[4][4] = {
    {7,12,17,22}, {5,9,14,20}, {4,11,16,23}, {6,10,15,21} };
static void md5_block(md5_ctx *c, const unsigned char *p) {
    unsigned int w[16], a = c->a, b = c->b, cc = c->c, d = c->d, f, t;
    int i, g;
    for (i = 0; i < 16; i++)
        w[i] = (unsigned int)p[i*4] | ((unsigned int)p[i*4+1] << 8) |
               ((unsigned int)p[i*4+2] << 16) | ((unsigned int)p[i*4+3] << 24);
    for (i = 0; i < 64; i++) {
        unsigned int sum;
        if (i < 16) { f = MD5_F(b,cc,d); g = i; }
        else if (i < 32) { f = MD5_G(b,cc,d); g = (5*i + 1) & 15; }
        else if (i < 48) { f = MD5_H(b,cc,d); g = (3*i + 5) & 15; }
        else { f = MD5_I(b,cc,d); g = (7*i) & 15; }
        t = d; d = cc; cc = b;
        sum = a + f + md5_K[i] + w[g];
        b = b + MD5_ROT(sum, md5_S[i >> 4][i & 3]);
        a = t;
    }
    c->a += a; c->b += b; c->c += cc; c->d += d;
}
static void md5_init(md5_ctx *c) {
    c->a = 0x67452301; c->b = 0xefcdab89; c->c = 0x98badcfe; c->d = 0x10325476;
    c->lo = c->hi = 0;
}
static void md5_update(md5_ctx *c, const unsigned char *p, unsigned int len) {
    unsigned int i, idx = c->lo & 63;
    c->lo += len;
    if (c->lo < len) c->hi++;
    for (i = 0; i < len; i++) {
        c->buf[idx++] = p[i];
        if (idx == 64) { md5_block(c, c->buf); idx = 0; }
    }
}
static void md5_final(md5_ctx *c, unsigned char out[16]) {
    unsigned char pad[64];
    unsigned int i, idx = c->lo & 63, padlen = (idx < 56) ? (56 - idx) : (120 - idx);
    unsigned int bits_lo = c->lo << 3, bits_hi = (c->hi << 3) | (c->lo >> 29);
    memset(pad, 0, sizeof(pad));
    pad[0] = 0x80;
    md5_update(c, pad, padlen);
    for (i = 0; i < 4; i++) {
        pad[i] = (unsigned char)(bits_lo >> (8*i));
        pad[i+4] = (unsigned char)(bits_hi >> (8*i));
    }
    md5_update(c, pad, 8);
    for (i = 0; i < 4; i++) {
        out[i] = (unsigned char)(c->a >> (8*i)); out[4+i] = (unsigned char)(c->b >> (8*i));
        out[8+i] = (unsigned char)(c->c >> (8*i)); out[12+i] = (unsigned char)(c->d >> (8*i));
    }
}
void md5(const unsigned char *in, unsigned int len, unsigned char out[16]) {
    md5_ctx c;
    md5_init(&c);
    md5_update(&c, in, len);
    md5_final(&c, out);
}
