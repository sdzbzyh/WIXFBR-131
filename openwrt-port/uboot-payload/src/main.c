/* main.c — ubkk.bin 入口（脚手架：RE 完成前仅自检+打印）
 * 架构：本 payload 由 `sqload 0x9E000000 ubkk.bin; go` 加载；
 * 调用厂商 U-Boot 已运行实例的函数（va_table.h 直通）。
 * 阶段2（VA 表填满后）：failsafe+httpd+telnetd 移植（vendor/ubootkit-uboot/ 拷贝修改）。 */
#include "shim.h"

int __attribute__((section(".text.ubkk_main"))) ubkk_main(void) {
    ub_printf("\n[uBootKit] ubkk.bin loaded @0x9E000000 (scaffold)\n");
    ub_printf("[uBootKit] printf passthrough OK (VA %#x)\n", VA_printf);
    /* TODO(RE地图.md §五): eth/flash/console getc 直通自检 */
    return 0; /* 返回 → go 回到 bootcmd 继续 → failsafe 窗口 */
}
