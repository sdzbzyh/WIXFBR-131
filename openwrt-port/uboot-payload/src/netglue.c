/* netglue.c — uBootKit 载荷兼容层实现（自建，非厂商文件）
 * 供 vendor_net/{tcp,httpd,telnetd,dhcpd}.c（逐字拷贝）链接：
 *  - mini libc / mini printf（capture 模式供 telnetd 捕获）
 *  - CP0 计时（udelay 160tick/µs 已实证）+ 自建堆（0x9E200000 载荷窗）
 *  - run_command → find_cmd+handler 直呼（§十六；VA_find_cmd=0x9DC0CB90 真入口=2026-12-19 定谳）
 *  - net 核心：eth 头/IP 头/UDP 头构建、UDP 分发、ARP、收包分发
 * 以太网收发经 eth_device vtable 直呼（dev 由 0x9DC33FB0 全局取；指针三重校验）。
 * 2026-12-18 形态审计定谳：VA_puts/getenv/setenv/eth_* 簇均中段错位（见 va_table.h），
 * 一律禁用——puts 走 printf；getenv/setenv 走本地 env 解析/命令表；eth 走 vtable。 */
#include <common.h>
#include <net.h>
#include <errno.h>
#include <capture.h>
#include <version.h>
#include "va_table.h"
#include "vacall.h"

/* 入口捕获的厂商 gp（P0 黄金态核心；main.c 在 ubkk_main 首句写入） */
u32 g_ubkk_vendor_gp = 0;

/* 前置声明（env/eth 区先于定义使用） */
int run_command(const char *cmd, int flag);
int ubkk_cap_suspend(void);
void ubkk_cap_resume(int o);
void *malloc(size_t n);
void free(void *p);

/* ================= mini libc ================= */
void *memcpy(void *d, const void *s, size_t n) {
    u8 *dd = d; const u8 *ss = s;
    while (n--) *dd++ = *ss++;
    return d;
}
void *memmove(void *d, const void *s, size_t n) {
    u8 *dd = d; const u8 *ss = s;
    if (dd < ss) { while (n--) *dd++ = *ss++; }
    else { dd += n; ss += n; while (n--) *--dd = *--ss; }
    return d;
}
void *memset(void *d, int c, size_t n) {
    u8 *dd = d;
    while (n--) *dd++ = (u8)c;
    return d;
}
int memcmp(const void *a, const void *b, size_t n) {
    const u8 *x = a, *y = b;
    while (n--) { if (*x != *y) return *x - *y; x++; y++; }
    return 0;
}
size_t strlen(const char *s) { const char *p = s; while (*p) p++; return (size_t)(p - s); }
char *strcpy(char *d, const char *s) { char *o = d; while ((*d++ = *s++)) ; return o; }
char *strncpy(char *d, const char *s, size_t n) {
    char *o = d;
    while (n && *s) { *d++ = *s++; n--; }
    while (n--) *d++ = 0;
    return o;
}
int strcmp(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return (int)(u8)*a - (int)(u8)*b;
}
int strncmp(const char *a, const char *b, size_t n) {
    while (n && *a && *a == *b) { a++; b++; n--; }
    return n ? (int)(u8)*a - (int)(u8)*b : 0;
}
char *strchr(const char *s, int c) {
    for (;; s++) { if (*s == (char)c) return (char *)s; if (!*s) return 0; }
}
char *strrchr(const char *s, int c) {
    const char *r = 0;
    for (;; s++) { if (*s == (char)c) r = s; if (!*s) return (char *)r; }
}
char *strstr(const char *h, const char *n) {
    size_t nl = strlen(n);
    if (!nl) return (char *)h;
    for (; *h; h++) if (*h == *n && !strncmp(h, n, nl)) return (char *)h;
    return 0;
}
unsigned long simple_strtoul(const char *cp, char **endp, unsigned int base) {
    unsigned long v = 0;
    if (!base) base = (cp[0] == '0' && (cp[1] == 'x' || cp[1] == 'X')) ? 16 : 10;
    if (base == 16 && cp[0] == '0' && (cp[1] == 'x' || cp[1] == 'X')) cp += 2;
    for (;;) {
        int d;
        char c = *cp;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (c >= 'a' && c <= 'z') d = c - 'a' + 10;
        else if (c >= 'A' && c <= 'Z') d = c - 'A' + 10;
        else break;
        if ((unsigned)d >= base) break;
        v = v * base + (unsigned)d;
        cp++;
    }
    if (endp) *endp = (char *)cp;
    return v;
}

/* ================= mini printf（含 capture） ================= */
static char *g_cap_buf = 0;
static unsigned int g_cap_sz, g_cap_len;
static int g_cap_on = 0;   /* 显式清零：.bss 垃圾=run_command 劫持源（2026-12-19） */

static void outc(char **p, char *end, char c) {
    if (g_cap_on) {
        if (g_cap_len + 1 < g_cap_sz) g_cap_buf[g_cap_len++] = c;
        return;
    }
    if (end && *p < end) *(*p)++ = c;
}
static void outs(char **p, char *end, const char *s, int width, int zero) {
    int n = 0;
    const char *q = s;
    while (*q++) n++;
    while (!zero && width > n) { outc(p, end, ' '); width--; }
    while (*s) outc(p, end, *s++);
    while (zero && width > n) { outc(p, end, '0'); width--; }
}
static void outn(char **p, char *end, unsigned long v, int base, int sign,
                 int width, int zero, int upper, int neg) {
    char tmp[24];
    int i = 0;
    const char *dig = upper ? "0123456789ABCDEF" : "0123456789abcdef";
    if (v == 0) tmp[i++] = '0';
    while (v) { tmp[i++] = dig[v % (unsigned)base]; v /= (unsigned)base; }
    if (neg) tmp[i++] = '-';
    /* 填零必须在数字前（2026-12-19 勘误：旧序=数字后补零→0x02 显示 "200"） */
    { int dlen = i;
      while (!zero && width > dlen) { outc(p, end, ' '); width--; }
      if (neg && zero) outc(p, end, '-');
      while (zero && width > dlen) { outc(p, end, '0'); width--; }
      while (i) outc(p, end, tmp[--i]);
    }
}
int vsnprintf(char *buf, size_t size, const char *fmt, __builtin_va_list ap) {
    char *p = buf, *end;
    /* 尺寸钳位：sprintf 传 0x7fffffff 时 32 位指针回绕→end<buf→p<end 恒假→
     * 恒空串（2026-12-19 实机定谳：env_load 的 sf read 令=空→net_ip=0→
     * arp_receive 首查静默退=历轮 web 全哑真根因） */
    if (size > 0x10000u) size = 0x10000u;
    end = size ? buf + size - 1 : 0;
    for (; *fmt; fmt++) {
        int width = 0, zero = 0, lng = 0, neg = 0;
        unsigned long v;
        if (*fmt != '%') { outc(&p, end, *fmt); continue; }
        fmt++;
        /* 旗解析：0/空格/-/#/+(# 必跳：env_load 的 "sf read %#x" 依赖；
         * 2026-12-19 勘误：漏 # 令命令串带未展开 %#x=废令） */
        for (;;) {
            if (*fmt == '0') { zero = 1; fmt++; }
            else if (*fmt == ' ' || *fmt == '-' || *fmt == '#' || *fmt == '+') { fmt++; }
            else break;
        }
        while (*fmt >= '0' && *fmt <= '9') { width = width * 10 + (*fmt - '0'); fmt++; }
        while (*fmt == 'l' || *fmt == 'z' || *fmt == 'h') { lng = (*fmt == 'l') ? 1 : lng; fmt++; }
        switch (*fmt) {
        case 'c': { char c = (char)__builtin_va_arg(ap, int); outc(&p, end, c); break; }
        case 's': { char *s = __builtin_va_arg(ap, char *); outs(&p, end, s ? s : "(null)", width, zero); break; }
        case 'd': case 'i': {
            long sv = lng ? __builtin_va_arg(ap, long) : __builtin_va_arg(ap, int);
            if (sv < 0) { neg = 1; v = (unsigned long)(-sv); } else v = (unsigned long)sv;
            outn(&p, end, v, 10, 1, width, zero, 0, neg);
            break;
        }
        case 'u':
            v = lng ? __builtin_va_arg(ap, unsigned long) : __builtin_va_arg(ap, unsigned int);
            outn(&p, end, v, 10, 0, width, zero, 0, 0);
            break;
        case 'x':
            v = lng ? __builtin_va_arg(ap, unsigned long) : __builtin_va_arg(ap, unsigned int);
            outn(&p, end, v, 16, 0, width, zero, 0, 0);
            break;
        case 'X':
            v = lng ? __builtin_va_arg(ap, unsigned long) : __builtin_va_arg(ap, unsigned int);
            outn(&p, end, v, 16, 0, width, zero, 1, 0);
            break;
        case 'p': {
            void *pv = __builtin_va_arg(ap, void *);
            outc(&p, end, '0'); outc(&p, end, 'x');
            outn(&p, end, (unsigned long)pv, 16, 0, 8, 1, 0, 0);
            break;
        }
        case '%': outc(&p, end, '%'); break;
        default: outc(&p, end, '%'); if (*fmt) outc(&p, end, *fmt); break;
        }
    }
    if (size) *p = 0;
    return (int)(p - buf);
}
int snprintf(char *buf, size_t size, const char *fmt, ...) {
    __builtin_va_list ap;
    int r;
    __builtin_va_start(ap, fmt);
    r = vsnprintf(buf, size, fmt, ap);
    __builtin_va_end(ap);
    return r;
}
int sprintf(char *buf, const char *fmt, ...) {
    __builtin_va_list ap;
    int r;
    __builtin_va_start(ap, fmt);
    r = vsnprintf(buf, 0x7fffffff, fmt, ap);
    __builtin_va_end(ap);
    return r;
}
/* printf：全参本地格式化后单 %s 转发真机 printf。
 * 2026-12-23 勘误：旧版"fmt+最多5参转发"封顶丢参——tx dst 8 参只到 a5，
 * 后 4 参读栈垃圾(gp/ra)。自 format+%s 转发=参数个数不限（P1 实证通路）。 */
int printf(const char *fmt, ...) {
    __builtin_va_list ap;
    char lbuf[1024];
    int r;
    __builtin_va_start(ap, fmt);
    r = vsnprintf(lbuf, sizeof(lbuf), fmt, ap);
    __builtin_va_end(ap);
    if (g_cap_on) {
        const char *q = lbuf;
        while (*q) outc(0, 0, *q++);
        return r;
    }
    return vacall2((const void *)VA_printf, (int)"%s", (int)lbuf);
}
int puts(const char *s) {
    if (g_cap_on) {
        while (*s) outc(0, 0, *s++);
        return 0;
    }
    /* VA_puts=中段错位禁用（2026-12-18）；走已实证的 printf 通路（U-Boot puts 语义=补换行） */
    printf("%s\n", s);
    return 0;
}
int putc(int c) {
    if (g_cap_on) { outc(0, 0, (char)c); return c; }
    printf("%c", c);
    return c;
}
int getc(void) { return -1; }   /* 载荷不读串口（telnetd 走 TCP） */
int tstc(void) { return 0; }
int ctrlc(void) { return 0; } /* 载荷不中断（守护循环） */

int call_func_capture(ubk_cap_fn_t fn, void *arg, char *buf,
                      unsigned int bufsz, unsigned int *outlen) {
    int r;
    g_cap_buf = buf; g_cap_sz = bufsz; g_cap_len = 0; g_cap_on = 1;
    r = fn(arg);
    g_cap_on = 0;
    if (bufsz) buf[g_cap_len < bufsz ? g_cap_len : bufsz - 1] = 0;
    if (outlen) *outlen = g_cap_len;
    return r;
}

const char version_string[] = U_BOOT_VERSION;

/* ================= CP0 计时（160 tick/µs 实证） ================= */
/* get_timer 按 U-Boot 约定返回毫秒（厂商 get_timer@0x9dc00eec 同为 160000
 * tick/ms）；tcp/arp/httpd 的超时常量全是 ms。差值累加跨 CP0 的 26.8s 回绕：
 * 有连接时服务环每圈读取（远短于回绕）；空闲期漏掉的回绕只影响绝对值，
 * 不影响任何超时区间。 */
#define TICKS_PER_MS 160000u
static u32 g_ticks_last = 0;
static u32 g_ticks_rem = 0;
static unsigned long g_ms = 0;
u32 ubkk_ticks_now(void) { return cp0_count(); }
static unsigned long ubkk_ms_now(void) {
    u32 now = cp0_count();
    u32 d = now - g_ticks_last;
    g_ticks_last = now;
    g_ms += d / TICKS_PER_MS;
    g_ticks_rem += d % TICKS_PER_MS;
    if (g_ticks_rem >= TICKS_PER_MS) { g_ticks_rem -= TICKS_PER_MS; g_ms++; }
    return g_ms;
}
void reset_timer(void) { (void)ubkk_ms_now(); g_ms = 0; g_ticks_rem = 0; }
unsigned long get_timer(unsigned long base) { return ubkk_ms_now() - base; }
void udelay(unsigned long us) {
    u32 t0 = cp0_count();
    while ((u32)(cp0_count() - t0) < (u32)us * 160U)
        ;
}

/* ================= env（本地双槽解析；VA_getenv/setenv 错位禁用 2026-12-18） =================
 * env 分区双槽：0xFA0000=B（实机活化槽）/0xF80000=A，各 64KiB。
 * 布局宽容：前 4 字节非可打印则视为 crc 头跳过；其后 "name=value\0" 串至 \0\0。
 * 取值走本地缓存；写值除更新缓存外再经命令表 setenv 同步厂商 RAM env
 * （供其后厂商命令（sf/tftp 等）读 fileaddr/filesize 等变量）。 */
static char g_env_names[64][28] = {{0}};
static char g_env_vals[64][80] = {{0}};
static int g_env_n = -1; /* -1=未载入；>=0=已载入条数（0=空/失败） */

static void env_parse_into(unsigned char *buf, unsigned int len) {
    unsigned int i = 0;
    /* U-Boot 冗余 env 扇区：crc32(4B)+flags(1B)+数据@5（2026-12-23 U7.bin
     * 双槽离线定谳：旧跳 4=flags 混入首条键名；flags==0 时首字节 NUL=误判空槽） */
    if (len > 5 && (buf[0] < 32 || buf[0] > 126)) i = 5;
    while (i < len && g_env_n < 64) {
        unsigned int s = i;
        unsigned int eq = 0;
        while (i < len && buf[i]) { if (buf[i] == '=' && !eq) eq = i; i++; }
        if (i == s) break; /* 空串=结尾 */
        if (eq && eq - s < 28 && i - eq - 1 < 80) {
            unsigned int k;
            for (k = 0; k < eq - s; k++) g_env_names[g_env_n][k] = (char)buf[s + k];
            g_env_names[g_env_n][eq - s] = 0;
            for (k = 0; k < i - eq - 1; k++) g_env_vals[g_env_n][k] = (char)buf[eq + 1 + k];
            g_env_vals[g_env_n][i - eq - 1] = 0;
            g_env_n++;
        }
        i++;
    }
}

/* 扇区 flags 字节（crc 后第 5 字节）：==1 活化槽（2026-12-23 U7.bin 定谳：
 * A@0xF80000=0x01 活化，B@0xFA0000=0x00 废）；二进制头缺失回 -1。 */
static int env_blob_flags(const unsigned char *buf, int len) {
    if (len > 5 && (buf[0] < 32 || buf[0] > 126)) return buf[4];
    return -1;
}
static void env_load(void) {
    unsigned char *blob;
    int cap;
    if (g_env_n >= 0) return;
    g_env_n = 0; /* 先置 0：解析期 shell_wl 的 live getenv 不得递归重入 */
    blob = (unsigned char *)malloc(131072);
    if (!blob) return;
    cap = ubkk_cap_suspend();
    {
        char cmd[80];
        /* 2026-12-19 实机定谳：sf read 前必须 sf probe 选中器件，否则
         * 'No SPI flash selected'→env 空→net_ip=0→ARP 全哑（v4.8 自探） */
        run_command("sf probe 0 0 0", 0);
        sprintf(cmd, "sf read %#x 0xF80000 0x10000", (int)(u32)blob);
        run_command(cmd, 0);
        sprintf(cmd, "sf read %#x 0xFA0000 0x10000", (int)(u32)(blob + 65536));
        run_command(cmd, 0);
    }
    /* 槽选择：flags==1 活化槽优先（旧"B 优先"记法已由 U7.bin 双槽推翻）；
     * 无活化标记则 A 主槽优先，互为兜底。 */
    {
        int fa = env_blob_flags(blob, 65536), fb = env_blob_flags(blob + 65536, 65536);
        unsigned char *prim = (fb == 1 && fa != 1) ? blob + 65536 : blob;
        unsigned char *secd = (prim == blob) ? blob + 65536 : blob;
        env_parse_into(prim, 65536);
        if (g_env_n == 0) env_parse_into(secd, 65536);
    }
    ubkk_cap_resume(cap);
    free(blob);
}

char *getenv(const char *name) {
    int i;
    if (!name) return 0;
    env_load();
    for (i = 0; i < g_env_n; i++)
        if (!strcmp(g_env_names[i], name)) return g_env_vals[i];
    return 0;
}

int setenv(const char *name, const char *value) {
    int i;
    char cmd[128];
    if (!name || !value) return 1;
    env_load();
    for (i = 0; i < g_env_n; i++) {
        if (!strcmp(g_env_names[i], name)) break;
    }
    if (i == g_env_n) {
        if (g_env_n >= 64) return 1; /* 表满：拒绝（64 项对救援场景充裕） */
        strncpy(g_env_names[i], name, sizeof(g_env_names[0]) - 1);
        g_env_names[i][sizeof(g_env_names[0]) - 1] = 0;
        g_env_n++;
    }
    strncpy(g_env_vals[i], value, sizeof(g_env_vals[0]) - 1);
    g_env_vals[i][sizeof(g_env_vals[0]) - 1] = 0;
    /* 同步厂商 RAM env（命令表真入口；写 FLASH 仍归 saveenv，载荷永不触发） */
    {
        int cap = ubkk_cap_suspend();
        sprintf(cmd, "setenv %s %s", name, value);
        run_command(cmd, 0);
        ubkk_cap_resume(cap);
    }
    return 0;
}

/* ================= 堆（0x9E200000，载荷窗内 3MiB，bump 分配） ================= */
#define HEAP_BASE 0x9E200000u
#define HEAP_SIZE 0x00300000u
static u32 g_heap_ptr = HEAP_BASE;
static u32 g_heap_end = HEAP_BASE + HEAP_SIZE;
void *malloc(size_t n) {
    u32 p;
    n = (n + 15u) & ~15u;
    if (!n) n = 16;
    if (g_heap_ptr + n > g_heap_end) return 0;
    p = g_heap_ptr;
    g_heap_ptr += n;
    return (void *)p;
}
void free(void *p) { (void)p; }          /* bump 堆不回收（救援载荷生命周期短） */
void *calloc(size_t n, size_t s) {
    void *p = malloc(n * s);
    if (p) memset(p, 0, n * s);
    return p;
}
void *realloc(void *p, size_t n) {
    void *q = malloc(n);
    if (q && p) memcpy(q, p, n); /* 保守拷贝 n 字节（原块大小未知，调用方按需） */
    return q;
}

/* ================= run_command → find_cmd+handler（§十六） ================= */
typedef int (*cmd_handler_t)(const void *row, int flag, int argc, char **argv);

#define CMD_BUF_MAX 192

static int rc_split(char *buf, char **argv, int max) {
    int argc = 0;
    char *p = buf;
    while (*p && argc < max) {
        while (*p == ' ' || *p == '\t') *p++ = 0;
        if (!*p) break;
        argv[argc++] = p;
        while (*p && *p != ' ' && *p != '\t') p++;
    }
    return argc;
}
int run_command(const char *cmd, int flag) {
    char line[CMD_BUF_MAX];
    char *argv[12];
    int argc;
    const char *s;
    (void)flag;
    if (!cmd) return -1;
    /* 远端捕获上下文（telnetd/webterm 经 call_func_capture）→ M4 白名单解释器。
     * 厂商输出不进捕获（陷阱④），故远端命令全部自实现；内部调用（g_cap_on=0）
     * 仍走 find_cmd 直呼。 */
    {
        extern int shell_exec(const char *line);
        if (g_cap_on) return shell_exec(cmd);
    }
    s = cmd;
    while (*s == ' ') s++;
    strncpy(line, s, sizeof(line) - 1);
    line[sizeof(line) - 1] = 0;
    argc = rc_split(line, argv, 12);
    if (!argc) return 0;
    {
        const void *row = (const void *)vacall1((const void *)VA_find_cmd, (int)argv[0]);
        if (!row) {
            printf("Unknown command '%s' - try 'help'\n", argv[0]);
            return 1;
        }
        return ((cmd_handler_t)(*(volatile int *)((const char *)row + CMDTBL_CMD_OFF)))(
            row, 0, argc, argv);
    }
}

/* ================= net 核心（签名对齐 u-boot-2016/net/net.c） ================= */
struct in_addr net_ip, net_netmask, net_gateway, net_server_ip, net_dns_server;
u8 net_ethaddr[6], net_null_ethaddr[6] = {0, 0, 0, 0, 0, 0};
u8 net_bcast_ethaddr[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
static u8 g_tx_buf[1600];
u8 *net_tx_packet = g_tx_buf;
u16 net_our_vlan = 0xffff; /* VLAN_NONE */

static rxhand_f *g_udp_handler = 0;
static rxhand_f *g_arp_handler;
static void dummy_handler(u8 *pkt, unsigned dport, struct in_addr sip,
                          unsigned sport, unsigned len) { (void)pkt;(void)dport;(void)sip;(void)sport;(void)len; }
rxhand_f *net_get_udp_handler(void) { return g_udp_handler; }
void net_set_udp_handler(rxhand_f *f) { g_udp_handler = f ? f : dummy_handler; }
rxhand_f *net_get_arp_handler(void) { return g_arp_handler; }
void net_set_arp_handler(rxhand_f *f) { g_arp_handler = f; }
void net_clear_handlers(void) { net_set_udp_handler(0); g_arp_handler = 0; }
void net_set_state(enum net_loop_state s) { (void)s; }
int net_update_ether(struct ethernet_hdr *et, u8 *addr, u32 prot) {
    memcpy(et->et_dest, addr, 6);
    et->et_protlen = htons(prot);
    return ETHER_HDR_SIZE;
}
void net_init(void) { net_clear_handlers(); }

void net_copy_ip(void *to, struct in_addr *from) { memcpy(to, from, sizeof(*from)); }

u16 compute_ip_checksum(void *p, int len) {
    const u16 *w = p;
    u32 ssum = 0;
    while (len > 1) { ssum += *w++; len -= 2; }
    if (len) ssum += *(const u8 *)w;
    while (ssum >> 16) ssum = (ssum & 0xffff) + (ssum >> 16);
    return (u16)~ssum;
}

static u16 g_ip_id;
void net_set_ip_header(u8 *pkt, struct in_addr dest, struct in_addr source) {
    struct ip_hdr *ip = (struct ip_hdr *)pkt;
    ip->ip_hl_v = 0x45;
    ip->ip_tos = 0;
    ip->ip_len = 0;
    ip->ip_id = htons(g_ip_id++);
    ip->ip_off = htons(IP_FLAGS_DFRAG);
    ip->ip_ttl = 255;
    ip->ip_p = 0;
    ip->ip_sum = 0;
    net_copy_ip(&ip->ip_src, &source);
    net_copy_ip(&ip->ip_dst, &dest);
}

int net_set_ether(u8 *xet, const u8 *dest_ethaddr, u32 prot) {
    struct ethernet_hdr *et = (struct ethernet_hdr *)xet;
    memcpy(et->et_dest, dest_ethaddr, 6);
    memcpy(et->et_src, net_ethaddr, 6);
    et->et_protlen = htons(prot);
    return ETHER_HDR_SIZE;
}

void net_set_ip_header_tcp(u8 *pkt, struct in_addr dest, struct in_addr source,
                           u16 pkt_len, u8 proto) {
    struct ip_udp_hdr *ip = (struct ip_udp_hdr *)pkt;
    ip->ip_hl_v = 0x45;
    ip->ip_tos = 0;
    ip->ip_len = htons(pkt_len);
    ip->ip_p = proto;
    ip->ip_id = htons(g_ip_id++);
    ip->ip_off = htons(IP_FLAGS_DFRAG);
    ip->ip_ttl = 255;
    ip->ip_sum = 0;
    net_copy_ip(&ip->ip_src, &source);
    net_copy_ip(&ip->ip_dst, &dest);
    ip->ip_sum = compute_ip_checksum(ip, IP_HDR_SIZE);
}

void net_set_udp_header(u8 *pkt, struct in_addr dest, int dport, int sport, int len) {
    struct ip_udp_hdr *ip = (struct ip_udp_hdr *)pkt;
    if (len & 1)
        pkt[IP_UDP_HDR_SIZE + len] = 0;
    net_set_ip_header(pkt, dest, net_ip);
    ip->ip_len = htons(IP_UDP_HDR_SIZE + len);
    ip->ip_p = IPPROTO_UDP;
    ip->ip_sum = compute_ip_checksum(ip, IP_HDR_SIZE);
    ip->udp_src = htons(sport);
    ip->udp_dst = htons(dport);
    ip->udp_len = htons(UDP_HDR_SIZE + len);
    ip->udp_xsum = 0;
}

/* ================= eth：vtable 直呼（2026-12-19 真映射定谳版） =================
 * dev* 双级寻址（0x9DC04454 簇逐句实证）：槽 0x9DC2C63C → SB 锚 → [SB-0x2D18]。
 * vtable 布局（分发现场签名铁证，旧记 send/recv 互换已改正）：
 *   init@0x20(dev,bd)｜send@0x24(dev,pkt,len)｜recv@0x28(dev)｜halt@0x2c(dev)。
 * 呼前指针分层校验（2026-12-19 实机勘误）：SB/槽落码窗 0x9DBF0000..0x9DE00000；
 * **dev* 是 malloc 堆对象**（实机 0x9b0601d8），须落 RAM 窗 0x80000000..0xC0000000
 * （KSEG0/KSEG1 512MB）——旧窗只认码窗恒拒真堆指针（v4 实机 eth 全 -1 根因）；
 * fn（函数指针）恒落码窗。否则拒绝呼调并回负值（自证只读、零盲呼）。 */
static u32 eth_dev_ptr(void) {
    u32 sb = *(volatile u32 *)VA_ETH_SB_SLOT;
    u32 p;
    if (!(sb >= 0x9DBF0000u && sb < 0x9DE00000u && (sb & 3u) == 0)) return 0;
    p = *(volatile u32 *)(sb + ETH_CUR_OFF);
    return (p >= 0x80000000u && p < 0xC0000000u && (p & 3u) == 0) ? p : 0;
}
static int eth_slot_call(int off, int a0, int a1) {
    u32 dev = eth_dev_ptr();
    u32 fn;
    if (!dev) return -1;
    fn = *(volatile u32 *)(dev + off);
    if (!(fn >= 0x9DBF0000u && fn < 0x9DE00000u && (fn & 3u) == 0)) return -2;
    return vacall2((const void *)fn, a0, a1);
}
static int eth_slot_call3(int off, int a0, int a1, int a2) {
    u32 dev = eth_dev_ptr();
    u32 fn;
    if (!dev) return -1;
    fn = *(volatile u32 *)(dev + off);
    if (!(fn >= 0x9DBF0000u && fn < 0x9DE00000u && (fn & 3u) == 0)) return -2;
    return vacall3((const void *)fn, a0, a1, a2);
}
int eth_getdev(void) { return (int)eth_dev_ptr(); }
int eth_halt(void)    { return eth_slot_call(ETH_HALT_OFF, (int)eth_dev_ptr(), 0); }   /* halt(dev) */
static u8 s_bd[64] = {0};   /* 合成 bd_t 兜底（.data 显式清零；bi_enetaddr@8=U-Boot 1.3.4 布局） */
int eth_init(void) {                                                              /* init(dev,bd) */
    /* 驱动簇反汇编实证无 bd 结构解引用（$a1 全为 MMIO/串参），传合成缓冲=零成本保险 */
    int i;
    for (i = 0; i < 6; i++) s_bd[8 + i] = net_ethaddr[i];
    return eth_slot_call(ETH_INIT_OFF, (int)eth_dev_ptr(), (int)s_bd);
}
int eth_rx(void)      { return eth_slot_call(ETH_RECV_OFF, (int)eth_dev_ptr(), 0); }   /* recv(dev) */
int eth_send(u8 *pkt, int len) {                                                   /* send(dev,pkt,len) */
    return eth_slot_call3(ETH_SEND_OFF, (int)eth_dev_ptr(), (int)pkt, len);
}
/* ===== 直驱收发（2026-12-22 v4.11：绕开厂商 beceem_send/recv，直操 DMA 环） =====
 * 布局（init@0x9dc1f684 反汇编钉死，全 KSEG1 非缓存）：
 *   TXdesc=0xBFB01000 RXdesc=0xBFB08000 TXbounce=0xBFB10000，32B 描述符：
 *   [0..3]链/0、[4..7]buf BE、[10..11]len BE、[18..19]idx BE、[20]=状态；
 *   RX 就绪=desc[20]&0xf0==0xB0，len=desc[10..11] BE（去 4B FCS）；
 *   重臂=[8..9]/[20]/[21..23]=0、[10..11]=0x0640（recv@0x9dc1f504 复刻）。
 * 踢 TX：0xAF002094=desc（先写 0 强制首踢径）+0xAF002084|=1（run 位）。
 * 动机：厂商径 tftp 好、载荷死（send rc=1 线上无+drain 后环死）——差异只在
 * 呼方上下文；直驱=把该差异整个消掉。 */
#define TXD_BASE   0xBFB01000u
#define RXD_BASE   0xBFB08000u
#define TXB_BASE   0xBFB10000u
#define DESC_STRIDE 32u
#define BUF_STRIDE  1600u
#define RING_N      40u
#define REG_TXKICK  0xAF002094u
#define REG_TXRUN   0xAF002084u
static u32 s_tx_idx = 0, s_rx_idx = 0;

/* 厂商 lbu+sb 读改写复刻（2026-12-22）：send@0x9dc1f2dc 对描述符每字节
 * 先 lbu 后 sb——KSEG1 总线桥字节写可能需读前导；裸 sb 不复刻=疑不落盘。 */
static void rmw8(volatile u8 *p, u8 v) { (void)*p; *p = v; }

/* 2026-12-22 v4.14：弹跳拷贝走厂商 memcpy（gp-31364 槽=tftp 实证写法），
 * 并自厂商 TXidx/RXidx 变量续接环位（继承 tftp 引擎态配套）。 */
#define VEND_GP 0x9DC34620u
static void *vend_fn(int slot_off) {
    volatile u32 *slot = (volatile u32 *)(VEND_GP - (u32)slot_off);
    return (void *)(*slot);
}
unsigned net_seed_idx_from_vendor(void) {
    volatile u32 *txs = *(volatile u32 **)(VEND_GP - 31460u);
    volatile u32 *rxs = *(volatile u32 **)(VEND_GP - 32104u);
    s_tx_idx = (txs ? (*txs) : 0u) % RING_N;
    s_rx_idx = (rxs ? (*rxs) : 0u) % RING_N;
    return (s_tx_idx << 8) | s_rx_idx;
}

static void ddesc_put(u32 desc, u32 buf, u32 len, u32 idx) {
    volatile u8 *p = (volatile u8 *)desc;
    int i;
    for (i = 0; i < 4; i++) rmw8(p + i, 0);           /* link=0=链尾 */
    rmw8(p + 4, (u8)(buf >> 24)); rmw8(p + 5, (u8)(buf >> 16));
    rmw8(p + 6, (u8)(buf >> 8));  rmw8(p + 7, (u8)buf);
    rmw8(p + 8, 0); rmw8(p + 9, 0);
    rmw8(p + 10, (u8)(len >> 8)); rmw8(p + 11, (u8)len);
    for (i = 12; i <= 17; i++) rmw8(p + i, 0);
    rmw8(p + 18, (u8)(idx >> 8)); rmw8(p + 19, (u8)idx);
    rmw8(p + 20, 0); rmw8(p + 21, 0);
}

/* 读回诊断（首 4 发用）：描述符+弹跳缓冲+引擎寄存器快照 */
static void tx_probe(u32 desc, u32 buf) {
    volatile u8 *p = (volatile u8 *)desc;
    volatile u8 *b = (volatile u8 *)buf;
    printf("[uBootKit] tx-probe desc[0..7]=%02x%02x%02x%02x %02x%02x%02x%02x [10..11]=%02x%02x [18..23]=%02x%02x%02x%02x%02x%02x\n",
           p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7], p[10], p[11],
           p[18], p[19], p[20], p[21], p[22], p[23]);
    printf("[uBootKit] tx-probe bounce[0..15]=%02x%02x%02x%02x %02x%02x%02x%02x %02x%02x%02x%02x %02x%02x%02x%02x\n",
           b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],
           b[8], b[9], b[10], b[11], b[12], b[13], b[14], b[15]);
    printf("[uBootKit] tx-probe kick=0x%08x run=0x%08x ring0=0x%08x ring8=0x%08x mac-ctl=0x%08x phy-st=0x%08x\n",
           *(volatile u32 *)REG_TXKICK, *(volatile u32 *)REG_TXRUN,
           *(volatile u32 *)0xAF002000u, *(volatile u32 *)0xAF002080u,
           *(volatile u32 *)0xAF002800u, *(volatile u32 *)0xAF002838u);
}

int net_xmit_direct(const u8 *pkt, int len) {
    static int s_probe = 0;
    u32 idx = s_tx_idx;
    u32 desc = TXD_BASE + idx * DESC_STRIDE;
    u32 buf = TXB_BASE + idx * BUF_STRIDE;
    volatile u8 *b = (volatile u8 *)buf;
    int i;
    if (len < 0) return 0;
    if (len > 1522) len = 1522;
    /* 弹跳拷贝=厂商 memcpy（gp-31364 槽）——tftp 同一写法（v4.14 定案） */
    vacall3(vend_fn(31364), (int)buf, (int)pkt, len);
    ddesc_put(desc, buf, (u32)len, idx);
    /* 踢（厂商 send 精确逻辑）+ 铃（首踢径也响铃——保险） */
    {
        u32 reg = *(volatile u32 *)REG_TXKICK;
        if (reg == 0) {
            *(volatile u32 *)REG_TXKICK = desc;
            *(volatile u32 *)REG_TXRUN |= 1u;
        } else {
            u32 prev = TXD_BASE + ((idx == 0) ? (RING_N - 1u) : (idx - 1u)) * DESC_STRIDE;
            volatile u8 *pv = (volatile u8 *)prev;
            rmw8(pv + 0, (u8)(desc >> 24)); rmw8(pv + 1, (u8)(desc >> 16));
            rmw8(pv + 2, (u8)(desc >> 8));  rmw8(pv + 3, (u8)desc);
            *(volatile u32 *)REG_TXRUN |= 1u;
        }
    }
    /* 等引擎消费完本帧（desc[20] 回写 0x40，v4.13 实机读回）：单帧在途 = tftp
     * 同款节奏。TCP 连发否则会绕过 40 项环覆写未发描述符。超时 5ms 不死等。 */
    {
        volatile u8 *st = (volatile u8 *)desc + 20;
        u32 start = cp0_count();
        static int s_late = 0;
        while (!(*st & 0x40u)) {
            if (cp0_count() - start > 5u * TICKS_PER_MS) {
                if (s_late < 3) {
                    s_late++;
                    printf("[uBootKit] tx: idx=%u not consumed after 5ms (desc[20]=%02x)\n",
                           (int)idx, *st);
                }
                break;
            }
        }
    }
    if (s_probe < 4) {
        u32 t0, t1;
        s_probe++;
        /* ~1.5ms 后读回（160M ticks） */
        asm volatile("mfc0 %0, $9" : "=r"(t0));
        do { asm volatile("mfc0 %0, $9" : "=r"(t1)); } while ((t1 - t0) < 240000u);
        printf("[uBootKit] tx-probe #%d post-kick:\n", s_probe);
        tx_probe(desc, buf);
    }
    s_tx_idx = (idx + 1u) % RING_N;
    return 1;
}

int net_poll_direct(u8 *out, int outmax) {
    u32 idx = s_rx_idx;
    volatile u8 *p = (volatile u8 *)(RXD_BASE + idx * DESC_STRIDE);
    u32 len, buf, i;
    if ((p[20] & 0xf0u) != 0xB0u) return 0;
    len = ((u32)p[10] << 8) | p[11];
    buf = ((u32)p[4] << 24) | ((u32)p[5] << 16) | ((u32)p[6] << 8) | p[7];
    len = (len >= 4u) ? len - 4u : 0u;                /* 去 FCS */
    if (buf < 0x80000000u || buf >= 0xC0000000u) len = 0;    /* 缓冲指针 sanity */
    if (len > 1522u) len = 1522u;
    if ((int)len > outmax) len = (u32)outmax;
    for (i = 0; i < len; i++) out[i] = ((volatile u8 *)buf)[i];
    /* 拷完再重臂（厂商 recv 同序：拷→臂→推进；先臂则引擎可在拷贝中覆写缓冲） */
    rmw8(p + 8, 0); rmw8(p + 9, 0); rmw8(p + 20, 0);
    rmw8(p + 10, 0x06); rmw8(p + 11, 0x40);
    rmw8(p + 21, 0); rmw8(p + 22, 0); rmw8(p + 23, 0);
    s_rx_idx = (idx + 1u) % RING_N;
    return (int)len;
}

int net_send_packet(u8 *pkt, int len) {
    static int s_tx_log = 0;
    int rc, logged = 0;
    if (s_tx_log < 10) {
        s_tx_log++;
        logged = 1;
        printf("[uBootKit] tx #%d %dB proto=%04x dst=%02x:%02x:%02x:%02x:%02x:%02x\n",
               s_tx_log, len, (len >= 14) ? (u16)((pkt[12] << 8) | pkt[13]) : 0,
               (len >= 6) ? pkt[0] : 0, (len >= 6) ? pkt[1] : 0, (len >= 6) ? pkt[2] : 0,
               (len >= 6) ? pkt[3] : 0, (len >= 6) ? pkt[4] : 0, (len >= 6) ? pkt[5] : 0);
    }
    rc = net_xmit_direct(pkt, len);                   /* 直驱（v4.11） */
    if (logged) printf("[uBootKit] send rc=%d\n", rc);
    return rc;
}

struct in_addr string_to_ip(const char *s) {
    struct in_addr a;
    u32 v = 0;
    int i;
    for (i = 0; i < 4; i++) {
        unsigned long part = simple_strtoul(s, (char **)&s, 10);
        v = (v << 8) | (part & 0xff);
        if (*s == '.') s++;
    }
    a.s_addr = v;
    return a;
}
void ip_to_string(struct in_addr x, char *s) {
    u32 v = x.s_addr;
    sprintf(s, "%u.%u.%u.%u", (v >> 24) & 0xff, (v >> 16) & 0xff,
            (v >> 8) & 0xff, v & 0xff);
}

/* ================= 收包分发（eth 帧入栈） ================= */
void net_rx_input(u8 *pkt, int len) {
    static int s_rx_log = 0;
    struct ethernet_hdr *et = (struct ethernet_hdr *)pkt;
    u16 prot = ntohs(et->et_protlen);
    if (s_rx_log < 10 && len >= 14) {   /* 首 10 帧留痕（对照 tx #n 行诊断链路） */
        s_rx_log++;
        printf("[uBootKit] rx #%d %dB proto=%04x dst=%02x:%02x:%02x:%02x:%02x:%02x\n",
               s_rx_log, len, prot, pkt[0], pkt[1], pkt[2], pkt[3], pkt[4], pkt[5]);
    }
    if (prot == PROT_ARP) {
        /* 真 arp.c 的入口 */
        extern void arp_receive(struct ethernet_hdr *et, struct ip_udp_hdr *ip, int len);
        arp_receive(et, (struct ip_udp_hdr *)(pkt + ETHER_HDR_SIZE), len);
        return;
    }
    if (prot == PROT_IP) {
        struct ip_hdr *ip = (struct ip_hdr *)(pkt + ETHER_HDR_SIZE);
        int ihl = (ip->ip_hl_v & 0xf) * 4;
        int iplen;
        if (len < ETHER_HDR_SIZE + 20) return;
        /* 长度以 IP 总长为准：短帧带以太填充（纯 ACK 54B→线上 60B），按帧长算则
         * TCP 校验和必错、ACK 全丢（上游 net.c 同样先截到 ip_len）。 */
        iplen = ntohs(ip->ip_len);
        if (ihl < 20 || iplen < ihl || iplen > len - ETHER_HDR_SIZE) return;
        if (ip->ip_p == IPPROTO_TCP) {
            extern bool receive_tcp(struct ip_hdr *ip, int len, struct ethernet_hdr *et);
            receive_tcp(ip, iplen, et);
            return;
        }
        if (ip->ip_p == IPPROTO_UDP) {
            rxhand_f *h = g_udp_handler ? g_udp_handler : dummy_handler;
            struct udp_hdr *udp = (struct udp_hdr *)((u8 *)ip + ihl);
            unsigned int dport = ntohs(udp->udp_dst);
            unsigned int sport = ntohs(udp->udp_src);
            unsigned int ulen = ntohs(udp->udp_len);
            h((u8 *)udp + UDP_HDR_SIZE, dport, ip->ip_src, sport,
              ulen > UDP_HDR_SIZE ? ulen - UDP_HDR_SIZE : 0);
            return;
        }
    }
}

/* ================= 杂项（tcp.c 依赖） ================= */
unsigned long long lldiv(unsigned long long num, unsigned long long den) {
    return num / den; /* 仅商；tcp.c 只用商 */
}
u32 g_ticks_ref;
unsigned long get_ticks(void) { return (unsigned long)ubkk_ticks_now(); }
static u32 g_rand_state = 0x1234567u;
void srand(u32 seed) { g_rand_state = seed ? seed : 1u; }
int rand(void) {
    g_rand_state = g_rand_state * 1103515245u + 12345u;
    return (int)((g_rand_state >> 16) & 0x7fffu);
}

/* ================= httpd 依赖 shim ================= */
static struct ubk_gd g_gd = { 128u * 1024u * 1024u };
struct ubk_gd *gd = &g_gd;
void handle_start_led_state(void) {}
unsigned long strlcpy(char *d, const char *s, unsigned long n) {
    unsigned long i = 0;
    if (!n) return strlen(s);
    while (i + 1 < n && s[i]) { d[i] = s[i]; i++; }
    d[i] = 0;
    return strlen(s);
}
int strcasecmp(const char *a, const char *b) {
    for (;; a++, b++) {
        int ca = *a, cb = *b;
        if (ca >= 'A' && ca <= 'Z') ca += 32;
        if (cb >= 'A' && cb <= 'Z') cb += 32;
        if (ca != cb || !ca) return ca - cb;
    }
}
/* 上传/暂存安全窗：0xBE600000–0xBF200000（厂商 tftp 载入区,12MiB=fs0 整分区)；
 * 另留 0x9E500000–0x9E700000 小窗（回读校验 scratch,避开载荷 0x9E000000 与堆 0x9E200000–0x9E500000）。 */
int is_memory_region_available(unsigned long addr, unsigned long size) {
    if (addr >= 0xBE600000ul && addr + size <= 0xBF200000ul) return 1;
    return (addr >= 0x9E500000ul) && (addr + size <= 0x9E700000ul);
}

/* ================= 编译器运行时 ================= */
int bcmp(const void *a, const void *b, size_t n) { return memcmp(a, b, n); }
unsigned long long __udivdi3(unsigned long long num, unsigned long long den) {
    unsigned long long q = 0;
    int i;
    if (!den) return 0;
    for (i = 63; i >= 0; i--) {
        if ((num >> (unsigned)i) >= den) {
            num -= den << (unsigned)i;
            q |= 1ULL << (unsigned)i;
        }
    }
    return q;
}
unsigned long long __umoddi3(unsigned long long num, unsigned long long den) {
    return num - __udivdi3(num, den) * den;
}

/* do_reset：misc.c /reboot 处理器调用（用户经 /reboot 页显式触发）。走命令表 reset。 */
int do_reset(void *cmdtp, int flag, int argc, char *const argv[]) {
    (void)cmdtp; (void)flag; (void)argc; (void)argv;
    printf("[ubkk] do_reset -> run_command(reset)\n");
    return run_command("reset", 0);
}

/* 捕获暂停：内部 run_command（如 sf read）不进捕获、不触发白名单路由 */
int ubkk_cap_suspend(void) { int o = g_cap_on; g_cap_on = 0; return o; }
void ubkk_cap_resume(int o) { g_cap_on = o; }

int putchar(int c) { return putc(c); }

/* 停硬件看门狗（厂商 wd_set(0) 全函反编译定谳 2026-12-19）：
 * 芯片 [0xAF000000]&~0xF==0xBECE3520 → 控制位=[0xAF000030] bit3（3540 变体=bit2）。
 * 重装窗=[0xAF8050F4]=秒×80,000,000；上限 53s；厂商 sf 操作自臂 6s/停。
 * 载荷入口停之：防服务期被复位打断写流程；回 bootcmd 后 bootmngr 自行再臂。 */
void ubkk_wdt_stop(void) {
    u32 chip = (*(volatile u32 *)0xAF000000u) & ~0xFu;
    volatile u32 *ctl = (volatile u32 *)0xAF000030u;
    u32 bit = (chip == 0xBECE3520u) ? 3u : 2u;
    *ctl &= ~(1u << bit);
    printf("[uBootKit] wdt stopped (chip=%#x ctl=%#x)\n", (int)chip, (int)*ctl);
}
