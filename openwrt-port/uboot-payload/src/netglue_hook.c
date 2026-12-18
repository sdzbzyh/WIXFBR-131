/* netglue_hook.c — NetReceive gp-slot 旋绕钩（M1：占位；M2 RE 后填槽址） */
#include <common.h>
#include <net.h>

/* 待 RE：厂商 NetReceive 在 eth 驱动 recv 内的 gp-slot 字址（lw $t9,off($gp); jalr）。
 * 槽址=0 时仅提示。填入后：写槽=net_rx_input 包装（保存旧值，退出恢复）。 */
#define VA_NETRECEIVE_SLOT 0x00000000u

void net_rx_input(u8 *pkt, int len);

static void hook_dispatch(u8 *pkt, int len) {
    net_rx_input(pkt, len);
}

void net_hook_try_install(void) {
    if (!VA_NETRECEIVE_SLOT) {
        printf("[uBootKit] rx hook pending RE (NetReceive gp-slot) — services wired, wire input pending\n");
        return;
    }
    *(volatile u32 *)VA_NETRECEIVE_SLOT = (u32)hook_dispatch;
    printf("[uBootKit] rx hook installed @ %#x\n", VA_NETRECEIVE_SLOT);
}
