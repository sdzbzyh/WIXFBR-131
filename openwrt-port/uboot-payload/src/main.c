/* main.c — ubkk.bin 入口（阶段3：ABI 直呼自测版）
 * 加载: `sqload 0x9E000000 ubkk.bin; go`（go 返回 → bootcmd 续跑 = failsafe）
 * 本版自测链：printf → find_cmd("help"/"printenv") → printenv 处理器直呼 →
 *            eth_getdev 探测 → CP0 udelay 测速。全部只读/无副作用。 */
#include "va_table.h"
#include "vacall.h"

extern int ub_strlen(const char *s);
extern void *ub_memset(void *d, int c, unsigned n);

#define P0(fmt)            ((int (*)(const char*, ...))VA_printf)(fmt)
#define P1(fmt, a)         vacall2((const void*)VA_printf, (int)(fmt), (int)(a))
#define P2(fmt, a, b)      vacall3((const void*)VA_printf, (int)(fmt), (int)(a), (int)(b))

typedef int (*cmd_handler_t)(const void *row, int flag, int argc, char **argv);

int __attribute__((section(".text.ubkk_main"))) ubkk_main(void) {
    P0("\n[uBootKit] ubkk.bin @0x9E000000 — ABI self-test\n");
    P1("[uBootKit] printf passthrough OK (VA %#x)\n", VA_printf);

    /* 1) find_cmd 直呼（RE地图 §十六.2） */
    const char *name_help = "help";
    const void *row_help = (const void *)vacall1((const void*)VA_find_cmd, (int)name_help);
    P1("[uBootKit] find_cmd(\"help\") = %#x\n", (int)row_help);

    const char *name_pe = "printenv";
    const void *row_pe = (const void *)vacall1((const void*)VA_find_cmd, (int)name_pe);
    P1("[uBootKit] find_cmd(\"printenv\") = %#x\n", (int)row_pe);

    /* 2) 行+12 = handler（cmd_tbl: name@0,max@4,rep@8,cmd@12）→ 直呼 do_printenv（只读安全） */
    if (row_pe) {
        int h = *(volatile int *)((const char *)row_pe + CMDTBL_CMD_OFF);
        P1("[uBootKit] printenv handler = %#x\n", h);
        static char *av[2];
        av[0] = (char *)name_pe;
        av[1] = 0;
        int rc = ((cmd_handler_t)h)(row_pe, 0, 1, av);
        P1("[uBootKit] do_printenv rc=%d\n", rc);
    }

    /* 3) eth 探测（§十五 net/eth.c） */
    int dev = vacall0((const void*)VA_eth_getdev);
    P1("[uBootKit] eth_getdev = %#x\n", dev);

    /* 4) CP0 计时：udelay(1s) ≈ 160M tick */
    u32 t0 = ubkk_ticks();
    ubkk_udelay(1000000);
    u32 dt = ubkk_ticks() - t0;
    P1("[uBootKit] udelay(1s): ticks=%u (expect ~160000000)\n", (int)dt);

    P0("[uBootKit] self-test done; returning to bootcmd (failsafe)\n");
    return 0;
}
