/* compat/common.h — uBootKit 载荷的 U-Boot API 兼容层（自建，非厂商文件）
 * 为 vendor_net/{tcp,httpd,telnetd,dhcpd}.c（逐字拷贝自 vendor/ubootkit-uboot）提供
 * 编译环境；全部实现走 va_table.h 直呼真机 U-Boot 或自实现（见 netglue.c）。 */
#ifndef COMPAT_COMMON_H
#define COMPAT_COMMON_H
#define __UBOOT_COMPAT__ 1
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32;
typedef unsigned long long u64;
typedef unsigned char uint8_t; typedef unsigned short uint16_t; typedef unsigned int uint32_t;
typedef unsigned long ulong; typedef unsigned int size_t; typedef unsigned int ssize_t;
typedef unsigned char uchar;
typedef unsigned short __be16; typedef unsigned int __be32;
typedef int bool;
#define true 1
#define false 0
#ifndef NULL
#define NULL ((void *)0)
#endif
#define __packed __attribute__((packed))
#define __aligned(x) __attribute__((aligned(x)))
#define noinline __attribute__((noinline))
#define likely(x) (x)
#define unlikely(x) (x)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define min_t(t,a,b) ((t)(a)<(t)(b)?(t)(a):(t)(b))
#define max_t(t,a,b) ((t)(a)>(t)(b)?(t)(a):(t)(b))
#define DIV_ROUND_UP(n,d) (((n)+(d)-1)/(d))
#define BIT(n) (1u<<(n))
#define ALIGN(x,a) (((x)+(a)-1)&~((a)-1))
#define cpu_to_be16(x) ((__be16)(x))
#define cpu_to_be32(x) ((__be32)(x))
#define be16_to_cpu(x) ((u16)(x))
#define be32_to_cpu(x) ((u32)(x))
#define htons(x) ((__be16)(x))
#define ntohs(x) ((u16)(x))
#define htonl(x) ((__be32)(x))
#define ntohl(x) ((u32)(x))
#define WEXITSTATUS(x) (x)
#ifndef ETH_ALEN
#define ETH_ALEN 6
#endif
/* mini libc（netglue.c 实现） */
void *memcpy(void *d, const void *s, size_t n);
void *memmove(void *d, const void *s, size_t n);
void *memset(void *d, int c, size_t n);
int memcmp(const void *a, const void *b, size_t n);
size_t strlen(const char *s);
char *strcpy(char *d, const char *s);
char *strncpy(char *d, const char *s, size_t n);
int strcmp(const char *a, const char *b);
int strncmp(const char *a, const char *b, size_t n);
char *strchr(const char *s, int c);
char *strrchr(const char *s, int c);
char *strstr(const char *h, const char *n);
unsigned long simple_strtoul(const char *cp, char **endp, unsigned int base);
int snprintf(char *buf, size_t size, const char *fmt, ...);
int sprintf(char *buf, const char *fmt, ...);
int vsnprintf(char *buf, size_t size, const char *fmt, __builtin_va_list ap);
/* 控制台（真机 printf 直呼；capture 模式见 netglue.c） */
int printf(const char *fmt, ...);
int puts(const char *s);
int putc(int c);
int getc(void);
int tstc(void);
int ctrlc(void);
void udelay(unsigned long us);
unsigned long get_timer(unsigned long base);
void reset_timer(void);
/* 命令 */
int run_command(const char *cmd, int flag);
/* 堆 */
void *malloc(size_t n);
void free(void *p);
void *realloc(void *p, size_t n);
void *calloc(size_t n, size_t s);
/* 追加块（统一 guard 防重定义） */
#ifndef COMPAT_COMMON_EXTRAS
#define COMPAT_COMMON_EXTRAS
/* 追加：env */
char *getenv(const char *name);
int setenv(const char *name, const char *value);

/* 追加2：杂项 */
typedef unsigned int uintptr_t;
#define GENMASK(h, l) (((~0u) << (l)) & (~0u >> (31 - (h))))
#ifndef CONFIG_SYS_SDRAM_BASE
#define CONFIG_SYS_SDRAM_BASE 0x40000000u
#endif
#ifndef assert
#define assert(x) ((void)0)
#endif
#ifndef debug
#define debug(...) ((void)0)
#endif
#ifndef debug_cond
#define debug_cond(c, ...) ((void)0)
#endif
unsigned long long lldiv(unsigned long long num, unsigned long long den);
unsigned long get_ticks(void);
void srand(unsigned int seed);
int rand(void);

/* 链路层直调（tcp.c 用） */
int eth_send(unsigned char *pkt, int len);

#include <net.h>  /* arp.c 只 include common.h+arp.h；真树由 common.h 带入 net 声明 */

/* 追加3：httpd 依赖 */
unsigned long strlcpy(char *d, const char *s, unsigned long n);
int strcasecmp(const char *a, const char *b);
#define flush_cache(addr, size) ((void)0)
#define httpd_debug(...) ((void)0)
extern void handle_start_led_state(void);
struct ubk_gd { unsigned long ram_size; };
extern struct ubk_gd *gd;
#define DECLARE_GLOBAL_DATA_PTR extern struct ubk_gd *gd
/* 框架上传缓冲区=厂商 tftp 载入区（tftp_uboot/tftp_fs0 管线同址,fs0 级 12MiB 可用）。
 * 旧值 0x9E500000 仅 2MiB,挡 fs0 大文件;0x9E500000 窗改作回读校验 scratch。 */
#define IPQ_TFTP_MIN_ADDR 0xBE600000u
#define CMD_RET_SUCCESS 0
#define CMD_RET_FAILURE 1
#define CMD_RET_USAGE -1
#define IAC 255
#define offsetof(t, m) ((unsigned long)&((t *)0)->m)
int is_memory_region_available(unsigned long addr, unsigned long size);

#endif /* COMPAT_COMMON_EXTRAS */
#endif /* COMPAT_COMMON_H */

#ifdef COMPAT_COMMON_EXTRAS
#include <command.h>
/* misc.c reboot 处理器（netglue.c 实现：run_command("reset")） */
int do_reset(void *cmdtp, int flag, int argc, char *const argv[]);
#endif

#ifdef COMPAT_COMMON_EXTRAS
char *strdup(const char *s);
void set_default_env(const char *s);
#endif

#ifdef COMPAT_COMMON_EXTRAS
int gunzip(void *dst, int dstlen, unsigned char *src, unsigned long *lenp);
#endif
