/* main.c — ubkk.bin 入口（M1：net 服务集成版）
 * 加载: `sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000`（sqload 三参 [flash][path][mem]；go 须显式地址=实机勘误；go 返回 → bootcmd 续跑 = failsafe）
 * 自测链：printf → find_cmd → 处理器直呼 → eth 探测 → CP0 计时（ABI 冒烟）。
 * 服务：net_init → eth_halt/init → tcp_start → httpd(:80)/telnetd(:23)/dhcpd →
 *       泵环 eth_rx()+tcp_periodic_check()（接线模型照 uBootKit failsafe.c）。
 * 收包钩子：vendor NetReceive gp-slot 旋绕待 RE 钩挂（net_hook_try_install）。 */
#include "va_table.h"
#include "vacall.h"
#include <common.h>
#include <net.h>
#include <net/tcp.h>
#include <net/httpd.h>
#include <net/telnetd.h>
#include <net/dhcpd.h>
#include <capture.h>
#include <version.h>

typedef int (*cmd_handler_t)(const void *row, int flag, int argc, char **argv);

#define P0(fmt)            ((int (*)(const char*, ...))VA_printf)(fmt)
#define P1(fmt, a)         vacall2((const void*)VA_printf, (int)(fmt), (int)(a))
#define P2(fmt, a, b)      vacall3((const void*)VA_printf, (int)(fmt), (int)(a), (int)(b))

extern void net_hook_try_install(void);

static const char g_home_html[] =
    "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
    "<title>uBootKit failsafe</title></head><body>"
    "<h1>uBootKit U-Boot failsafe (M1)</h1>"
    "<p>WIXFBR-131 payload &mdash; " U_BOOT_VERSION "</p>"
    "<p>net/telnetd/dhcpd online. backup/restore/update UI in next milestone.</p>"
    "</body></html>";

static void home_cb(enum httpd_uri_handler_status status,
                    struct httpd_request *req,
                    struct httpd_response *resp) {
    (void)req;
    if (status != HTTP_CB_RESPONDING)
        return;
    resp->status = HTTP_RESP_STD;
    resp->info.code = 200;
    resp->info.content_type = "text/html";
    resp->info.content_length = (int)(sizeof(g_home_html) - 1);
    resp->data = g_home_html;
    resp->size = sizeof(g_home_html) - 1;
}

static void net_config_from_env(void) {
    const char *v;
    v = getenv("ipaddr");
    if (v) net_ip = string_to_ip(v);
    v = getenv("netmask");
    if (v) net_netmask = string_to_ip(v);
    v = getenv("gatewayip");
    if (v) net_gateway = string_to_ip(v);
    v = getenv("serverip");
    if (v) net_server_ip = string_to_ip(v);
    v = getenv("ethaddr");
    if (v && v[0]) {
        /* aa:bb:cc:dd:ee:ff */
        int i;
        for (i = 0; i < 6; i++) {
            net_ethaddr[i] = (u8)simple_strtoul(v, (char **)&v, 16);
            if (*v == ':') v++;
        }
    } else {
        /* 从 eth_device+0x38 enetaddr 取（§十五 结构） */
        u32 dev = *(volatile u32 *)VA_eth_bss_dev;
        if (dev)
            memcpy(net_ethaddr, (const void *)(dev + 0x38), 6);
    }
}

int __attribute__((section(".text.ubkk_main"))) ubkk_main(void) {
    P0("\n[uBootKit] ubkk.bin @0x9E000000 — ABI self-test\n");
    P1("[uBootKit] printf passthrough OK (VA %#x)\n", VA_printf);

    /* 1) find_cmd 直呼（RE地图 §十六.2） */
    const char *name_help = "help";
    const void *row_help = (const void *)vacall1((const void *)VA_find_cmd, (int)name_help);
    P1("[uBootKit] find_cmd(\"help\") = %#x\n", (int)row_help);

    const char *name_pe = "printenv";
    const void *row_pe = (const void *)vacall1((const void *)VA_find_cmd, (int)name_pe);
    P1("[uBootKit] find_cmd(\"printenv\") = %#x\n", (int)row_pe);

    /* 2) 行+12 = handler → 直呼 do_printenv（只读安全） */
    if (row_pe) {
        int h = *(volatile int *)((const char *)row_pe + CMDTBL_CMD_OFF);
        P1("[uBootKit] printenv handler = %#x\n", h);
        static char *av[2];
        av[0] = (char *)name_pe;
        av[1] = 0;
        int rc = ((cmd_handler_t)h)(row_pe, 0, 1, av);
        P1("[uBootKit] do_printenv rc=%d\n", rc);
    }

    /* 3) eth 探测 */
    int dev = vacall0((const void *)VA_eth_getdev);
    P1("[uBootKit] eth_getdev = %#x\n", dev);

    /* 4) CP0 计时 */
    u32 t0 = ubkk_ticks();
    ubkk_udelay(1000000);
    u32 dt = ubkk_ticks() - t0;
    P1("[uBootKit] udelay(1s): ticks=%u (expect ~160000000)\n", (int)dt);

    /* ===== M1：failsafe 网络服务 ===== */
    P0("[uBootKit] failsafe net bring-up\n");
    net_config_from_env();
    {
        char line[96];
        char ipbuf[16];
        ip_to_string(net_ip, ipbuf);
        sprintf(line, "[uBootKit] net_ip=%s  mac=%02x:%02x:%02x:%02x:%02x:%02x\n",
                ipbuf, net_ethaddr[0], net_ethaddr[1], net_ethaddr[2],
                net_ethaddr[3], net_ethaddr[4], net_ethaddr[5]);
        P1("%s", (int)line);
    }

    net_init();
    vacall0((const void *)VA_eth_halt);
    {
        int r = vacall0((const void *)VA_eth_init);
        P1("[uBootKit] eth_init rc=%d\n", r);
    }
    net_hook_try_install(); /* NetReceive gp-slot 旋绕（待 RE 钩挂则提示） */

    tcp_reset_all_conn();
    tcp_start();
    {
        struct httpd_instance *inst = httpd_create_instance(80);
        P1("[uBootKit] httpd instance = %#x\n", (int)inst);
        if (inst) {
            /* failsafe Web 模块注册（modules.h 真名；其余模块待移植） */
            extern void index_register_uri_handlers(struct httpd_instance *i);
            extern void html_register_uri_handlers(struct httpd_instance *i);
            extern void misc_register_uri_handlers(struct httpd_instance *i);
            extern void backup_register_uri_handlers(struct httpd_instance *i);
            extern void sysinfo_register_uri_handlers(struct httpd_instance *i);
            extern void upgrade_register_uri_handlers(struct httpd_instance *i);
            extern void env_register_uri_handlers(struct httpd_instance *i);
            extern void webterm_register_uri_handlers(struct httpd_instance *i);
            index_register_uri_handlers(inst);
            html_register_uri_handlers(inst);
            backup_register_uri_handlers(inst);
            sysinfo_register_uri_handlers(inst);
            env_register_uri_handlers(inst);
            webterm_register_uri_handlers(inst);
            misc_register_uri_handlers(inst);
            upgrade_register_uri_handlers(inst);
        }
    }
    {
        int r = dhcpd_start();
        P1("[uBootKit] dhcpd_start rc=%d\n", r);
    }
    {
        int r = telnetd_start(23);
        P1("[uBootKit] telnetd_start rc=%d\n", r);
    }

    P0("[uBootKit] service loop (eth_rx + tcp_periodic_check)\n");
    for (;;) {
        vacall0((const void *)VA_eth_rx);
        if (tcp_periodic_check())
            break;
    }

    P0("[uBootKit] tcp_done — cleanup and return to bootcmd\n");
    vacall0((const void *)VA_eth_halt);
    return 0;
}
