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

#define P0(fmt)            vacall1((const void*)VA_printf, (int)(fmt))
#define P1(fmt, a)         vacall2((const void*)VA_printf, (int)(fmt), (int)(a))
#define P2(fmt, a, b)      vacall3((const void*)VA_printf, (int)(fmt), (int)(a), (int)(b))
#define P3(fmt, a, b, c)   vacall4((const void*)VA_printf, (int)(fmt), (int)(a), (int)(b), (int)(c))
#define P4(fmt, a, b, c, d) vacall6((const void*)VA_printf, (int)(fmt), (int)(a), (int)(b), (int)(c), (int)(d), 0)
#define P5(fmt, a, b, c, d, e) vacall6((const void*)VA_printf, (int)(fmt), (int)(a), (int)(b), (int)(c), (int)(d), (int)(e))

extern void net_hook_try_install(void);
extern void ubkk_wdt_stop(void);
extern int run_command(const char *cmd, int flag);
extern int eth_getdev(void), eth_halt(void), eth_init(void), eth_rx(void);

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

/* 硬件单播过滤地址须等于本机宣告的 MAC，否则 ARP（广播）通而单播 TCP 全丢。
 * 厂商 eth_init 填的是 flash 里的 MAC，未必等于 env lanaddr。写法同 Linux bcmlan
 * （0xAF002840=mac[2..5]，0xAF002844=mac[0..1]；Linux 加载驱动时自行重写）。 */
static void set_rx_filter(void) {
    printf("[uBootKit] hw rx-filter mac was=%04x%08x (now = mac above)\n",
           *(volatile u32 *)0xAF002844u & 0xffffu, *(volatile u32 *)0xAF002840u);
    *(volatile u32 *)0xAF002840u = ((u32)net_ethaddr[2] << 24) | ((u32)net_ethaddr[3] << 16) |
                                   ((u32)net_ethaddr[4] << 8) | net_ethaddr[5];
    *(volatile u32 *)0xAF002844u = ((u32)net_ethaddr[0] << 8) | net_ethaddr[1];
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
    /* MAC 源：lanaddr 优先（2026-12-23 U7.bin+实机定谳：flash ethaddr=00:1D:88:1F:93:B9
     * 为旧厂值；U-Boot 启动把 ethaddr 改写为 lanaddr 进 RAM（printenv 实证=45:CA:4D）。
     * 镜像此语义，否则 ARP 应答报旧 MAC→PC 缓存错址→TCP 全丢。ethaddr 兜底。 */
    v = getenv("lanaddr");
    if (!v || !v[0]) v = getenv("ethaddr");
    if (v && v[0]) {
        /* aa:bb:cc:dd:ee:ff */
        int i;
        for (i = 0; i < 6; i++) {
            net_ethaddr[i] = (u8)simple_strtoul(v, (char **)&v, 16);
            if (*v == ':') v++;
        }
    } else {
        /* 从 eth_device+0x38 enetaddr 取（RE 旧注记位；仅兜底+零值守卫） */
        extern int eth_getdev(void);
        u32 dev = (u32)eth_getdev();
        int i, nz = 0;
        if (dev) {
            memcpy(net_ethaddr, (const void *)(dev + 0x38), 6);
            for (i = 0; i < 6; i++) if (net_ethaddr[i]) nz = 1;
            if (!nz) net_ethaddr[0] = 0x02; /* 全零拒：给本地管理位兜底 MAC 首字节 */
        }
    }
}

/* ---- 自测只读探针（RE §十六表界矛盾首启定谳；全程只读不触雷） ---- */
static int va_ok(u32 a) { return a >= 0x9C000000u && a < 0x9F000000u && (a & 3u) == 0; }
static int va_str_ok(u32 a) { return a >= 0x9C000000u && a < 0x9F000000u; }

static void probe_rows(u32 lo, u32 hi, int maxrows) {
    u32 r;
    int n = 0;
    if (!va_ok(lo) || !va_ok(hi) || hi <= lo || hi - lo > 0x20000u) {
        P2("[uBootKit] tbl bounds rejected: %#x..%#x\n", (int)lo, (int)hi);
        return;
    }
    for (r = lo; r + 24 <= hi && n < maxrows; r += 24) {
        u32 name = *(volatile u32 *)r;
        u32 cmd = *(volatile u32 *)(r + 12);
        char nm[12];
        int i;
        for (i = 0; i < 11; i++) {
            char c = va_str_ok(name) ? *(volatile char *)(name + i) : '?';
            nm[i] = (c >= 32 && c < 127) ? c : '.';
        }
        nm[11] = 0;
        P5("[uBootKit] row%d @%#x name=%#x cmd=%#x %s\n",
           n, (int)r, (int)name, (int)cmd, (int)nm);
        n++;
    }
    P1("[uBootKit] rows probed=%d\n", n);
}

int __attribute__((section(".text.ubkk_main"))) ubkk_main(void) {
    /* 首句捕获厂商 gp（= go 进入载荷时刻 $28 = P0 黄金态核心）。全汇编+$at 暂存：
     * 编译器会拿 $gp 当普通暂存器（本工程非 PIC），"=m" 形式的址基址准备会先毁掉
     * $gp 再存——2026-12-18 反汇编定谳，故地址装载/存储都锁在汇编内。 */
    /* 入口第一式：清 .bss（2026-12-19 实机定谳——objcopy 平铺不含 .bss，
     * 静态量=历史 RAM 垃圾：run 1(sqload 后≈0)通、run 2(tftp 后非零) printenv
     * 被 g_cap_on 垃圾劫进 shell_exec。边界=__bss_start/__bss_end（linker.ld）。
     * 必须在任何 C 之前、在 gp 捕获之前（g_ubkk_vendor_gp 自身在 .bss）。 */
    __asm__ volatile (
        "lui $1, %%hi(__bss_start)\n\t"
        "addiu $1, $1, %%lo(__bss_start)\n\t"
        "lui $2, %%hi(__bss_end)\n\t"
        "addiu $2, $2, %%lo(__bss_end)\n\t"
        "addiu $2, $2, 3\n\t"
        "addiu $3, $zero, -4\n\t"
        "and $2, $2, $3\n\t"
        "1: beq $1, $2, 2f\n\t"
        "nop\n\t"
        "sw $zero, 0($1)\n\t"
        "addiu $1, $1, 4\n\t"
        "b 1b\n\t"
        "nop\n\t"
        "2:"
        : : : "$1", "$2", "$3", "memory");
    __asm__ volatile ("lui $1, %%hi(g_ubkk_vendor_gp)\n\t"
                      "sw $gp, %%lo(g_ubkk_vendor_gp)($1)"
                      : : : "$1", "memory");
    /* 停硬件看门狗（厂商 wd_set(0) 同式：0xAF000030 bit3 清零；3520 芯片）。
     * 防服务期间被 53s 复位打断 /upload 写流程；回 bootcmd 后 bootmngr 自会再臂。 */
    ubkk_wdt_stop();
    P0("\n[uBootKit] ubkk.bin v4.15 @0x9E000000 — ABI self-test\n");
    P2("[uBootKit] printf passthrough OK (VA %#x, gp=%#x)\n", VA_printf, (int)g_ubkk_vendor_gp);

    /* 1a) find_cmd 表界/行形/码字只读自证（表界矛盾+入口双址对照定谳） */
    {
        u32 b0 = *(volatile u32 *)VA_CMDTBL_START_SLOT;   /* 表起点槽 gp-0x7964（真址 2026-12-19） */
        u32 b1 = *(volatile u32 *)VA_CMDTBL_END_SLOT;     /* 表终点槽 gp-0x7ce8 */
        P2("[uBootKit] tbl slots: lo=%#x hi=%#x\n", (int)b0, (int)b1);
        probe_rows(b0, b1, 8);
        P5("[uBootKit] find_cmd@%#x words: %#x %#x %#x %#x\n", VA_find_cmd,
           (int)*(volatile u32 *)VA_find_cmd, (int)*(volatile u32 *)(VA_find_cmd + 4),
           (int)*(volatile u32 *)(VA_find_cmd + 8), (int)*(volatile u32 *)(VA_find_cmd + 12));
        /* 真入口四字=0x3C1C0002 0x279C7A90 0x0339E021 0x27BDFFC8（2026-12-19 实机印证）
         * （lui $gp,2; addiu $gp,$gp,0x7a90; addu $gp,$gp,$t9; addiu $sp,-0x38）
         * ——日志自证入口=真 find_cmd（2026-12-19 全身定谳）。 */
    }

    /* 1b) find_cmd 直呼（RE地图 §十六.2）——呼前留痕，死亡点串口直接定谳 */
    P0("[uBootKit] call find_cmd(\"help\") ...\n");
    {
        const char *name_help = "help";
        const void *row_help = (const void *)vacall1((const void *)VA_find_cmd, (int)name_help);
        P1("[uBootKit] find_cmd(\"help\") = %#x\n", (int)row_help);
    }

    P0("[uBootKit] call find_cmd(\"printenv\") ...\n");
    {
        const char *name_pe = "printenv";
        const void *row_pe = (const void *)vacall1((const void *)VA_find_cmd, (int)name_pe);
        P1("[uBootKit] find_cmd(\"printenv\") = %#x\n", (int)row_pe);

        /* 2) 全链定谳：run_command("printenv") = find_cmd→handler→do_printenv
         * （复刻 /reboot→reset 同款派发链；输出厂商 env 列表自证） */
        if (row_pe && va_ok((u32)row_pe)) {
            int h = *(volatile int *)((const char *)row_pe + CMDTBL_CMD_OFF);
            int rc;
            P1("[uBootKit] printenv handler = %#x\n", h);
            P0("[uBootKit] call run_command(\"printenv\") ...\n");
            rc = run_command("printenv", 0);
            P1("[uBootKit] run_command(printenv) rc=%d\n", rc);
        }
    }

    /* 3) eth 探测（只读+分层：SB 锚→dev**→dev*→vtable，再 idempotent eth_halt） */
    {
        u32 sb = *(volatile u32 *)VA_ETH_SB_SLOT;
        u32 devp = (sb >= 0x9DBF0000u && sb < 0x9DE00000u && (sb & 3u) == 0)
                 ? (u32)*(volatile u32 *)(sb + ETH_CUR_OFF) : 0;
        int dev = eth_getdev();
        P2("[uBootKit] eth SB-slot=%#x SB=%#x\n", (int)VA_ETH_SB_SLOT, (int)sb);
        P1("[uBootKit] eth dev** slot value = %#x\n", (int)devp);
        P1("[uBootKit] eth dev* = %#x\n", dev);
        if (dev) {
            P4("[uBootKit] vtable init/send/recv/halt: %#x %#x %#x %#x\n",
               (int)*(volatile u32 *)(dev + ETH_INIT_OFF), (int)*(volatile u32 *)(dev + ETH_SEND_OFF),
               (int)*(volatile u32 *)(dev + ETH_RECV_OFF), (int)*(volatile u32 *)(dev + ETH_HALT_OFF));
            P3("[uBootKit] state@0x1c=%#x next@0x30=%#x enetaddr@0x38=%#x\n",
               (int)*(volatile u32 *)(dev + ETH_STATE_OFF), (int)*(volatile u32 *)(dev + ETH_NEXT_OFF),
               (int)*(volatile u32 *)(dev + 0x38));
        }
        P0("[uBootKit] call eth_halt ...\n");
        P1("[uBootKit] eth_halt rc=%d\n", eth_halt());
    }

    /* 4) CP0 计时 */
    u32 t0 = ubkk_ticks();
    ubkk_udelay(1000000);
    u32 dt = ubkk_ticks() - t0;
    P1("[uBootKit] udelay(1s): ticks=%u (expect ~160000000)\n", (int)dt);

    /* ===== M1：failsafe 网络服务 ===== */
    P0("[uBootKit] failsafe net bring-up\n");
    P0("[uBootKit] step: net config\n");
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
    set_rx_filter();

    P0("[uBootKit] step: engine inherit (no re-init — tftp 实证态)\n");
    net_init();
    /* 2026-12-22 v4.14：不再 halt/eth_init——tftp 用同引擎收发即好、唯我方多做
     * 二次 init（分支式 PHY 序列二跑走不同径=疑 TX 发射态坏）。直接继承 tftp
     * 留下的引擎态，索引从厂商 TXidx/RXidx 变量续接。 */
    {
        extern unsigned net_seed_idx_from_vendor(void);
        P1("[uBootKit] engine inherit: vendor idx seeded=%u\n", net_seed_idx_from_vendor());
    }
    /* 读回 mac-ctl/phy-st 钉真相（只读不改——引擎态=厂商 init 定的） */
    {
        u32 mc = *(volatile u32 *)0xAF002800u;
        u32 ps = *(volatile u32 *)0xAF002838u;
        P1("[uBootKit] mac-ctl=0x%08x\n", mc);
        P1("[uBootKit] phy-st=0x%08x\n", ps);
    }
    P0("[uBootKit] step: rx hook\n");
    net_hook_try_install(); /* NetReceive gp-slot 旋绕（待 RE 钩挂则提示） */

    P0("[uBootKit] step: tcp start\n");
    tcp_reset_all_conn();
    tcp_start();
    P0("[uBootKit] step: httpd\n");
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

    /* WP 上线保险（2026-12-22 RE 定谳：厂商 wp 上线函数 0x9DC08270 清
     * 0xAF006050 位 15|8 死 MAC + 置 flag@0x9DC2DFB0 + 尾跳 0xBFC00000
     * （reg 0xAF0067FC==0 或魔数 0xBFC02F00==0xDEAD0DD0 时）。防御：
     * ①魔数清零 ②0xBFC00000 放 jr $ra 空桩（stage1 重载 macxvi350.bin
     * 自然覆盖，安全）③环内每圈复臂 ④compare 前推静默厂商 timer_interrupt
     * （IRQ45，go 时注册的不可控异步源））。 */
    *(volatile u32 *)0xBFC02F00u = 0;
    *(volatile u32 *)0xBFC00000u = 0x03E00008u;   /* jr $ra */
    *(volatile u32 *)0xBFC00004u = 0;             /* nop（延迟槽） */
    {
        u32 cc;
        asm volatile("mfc0 %0, $9" : "=r"(cc));
        cc += 0x7FFFFFFFu;
        asm volatile("mtc0 %0, $11" :: "r"(cc));
    }
    P0("[uBootKit] wp-safe: magic cleared, 0xBFC00000 stubbed, irq45 stalled\n");

    /* 泵环带逃生窗（2026-12-19 实机教训：裸死循环=控制台一去不返）：
     * ① tcp_done 正常退出；② 30 分钟服务窗自动退出回 bootcmd；reset 兜底。
     * CP0 u32@160MHz 每 ~26.8s 回绕——逐圈差值检测回绕累计（27s/圈，~1% 早退无害）。 */
    P0("[uBootKit] service loop (eth_rx + tcp_periodic_check; 30min window)\n");
    {
        u32 last = ubkk_ticks(), acc = 0, secs = 0, now, why = 0, hb = 0;
        extern int rxq_pop(unsigned char **out, int *len);
        extern void net_rx_input(unsigned char *pkt, int len);
        for (;;) {
            /* 复臂（2026-12-22 v4.12 收敛）：MAC 位 15|8 仅在 TX 空闲
             * （0xAF002094==0）时置位——自清位每圈触发会冲掉在途 TX（实机
             * 定谳：send rc=1 线上无帧）；wimax 软门仍靠 flag 检+eth_init。 */
            if (*(volatile u32 *)0xAF002094u == 0u)
                *(volatile u32 *)0xAF006050u |= 0x8100u;
            if (*(volatile u32 *)0x9DC2DFB0u) {
                *(volatile u32 *)0x9DC2DFB0u = 0;
                eth_init();
                set_rx_filter();   /* eth_init 会把过滤地址写回 flash MAC */
                P0("[uBootKit] wimax-up gate cleared — mac rearmed\n");
            }
            {
                u32 cc;
                asm volatile("mfc0 %0, $9" : "=r"(cc));
                cc += 0x7FFFFFFFu;
                asm volatile("mtc0 %0, $11" :: "r"(cc));
            }
            {
                /* 帧从偏移 2 起放：14B 以太头之后的 IP/TCP 头落 4 字节边界
                 * （U-Boot 无非对齐异常修复，裸 lw 读错位字段=死机）。 */
                static unsigned char fbuf[2 + 1536] __attribute__((aligned(4)));
                unsigned char *frame = fbuf + 2;
                int n = 0, got;
                extern int net_poll_direct(unsigned char *out, int outmax);
                while ((got = net_poll_direct(frame, 1536)) > 0) {
                    net_rx_input(frame, got); n++;
                }
                static int drain_logs = 0;
                /* 只留前几轮痕迹：115200 串口上每轮三行≈10ms 阻塞，长传输会拖慢 */
                if (n && drain_logs < 8) {
                    drain_logs++;
                    P1("[uBootKit] rx drain: %d frame(s) fed\n", n);
                    P0("[uBootKit] post-drain A -> tcp check\n");
                    now = 0xA77Au;   /* 标记本轮有帧（B 标记用） */
                }
            }
            if (tcp_periodic_check()) { why = 1; break; }
            if (now == 0xA77Au) P0("[uBootKit] post-drain B -> ticks/heartbeat\n");
            now = ubkk_ticks();
            /* mod-2^32 差累加：recv 阻塞跨越回绕不丢时（2026-12-19 勘误：旧
             * now<last 判回绕在长阻塞下漏拍→30min 窗冻结+心跳永不现） */
            acc += (now - last);
            last = now;
            while (acc >= 160000000u) { acc -= 160000000u; secs++; }
            if (secs >= (hb + 1) * 2u) {   /* 2s 心跳（2026-12-22：判死点用，稳后可回 54s） */
                hb++;
                P1("[uBootKit] service alive #%u (Web http://192.168.15.1; 30min 后归还控制台)\n", hb);
            }
            if (secs >= 1800u) { why = 2; break; }
        }
        if (why == 1)
            P0("[uBootKit] tcp_done — cleanup and return to bootcmd\n");
        else
            P0("[uBootKit] service window (30min) elapsed — return to bootcmd (reset 兜底)\n");
    }
    eth_halt();
    return 0;
}
