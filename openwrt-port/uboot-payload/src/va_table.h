/* va_table.h — uBootKit payload → 厂商 U-Boot 符号直通表
 * 来源：openwrt-port/uboot-port/RE地图.md（A=已证实 / B=调用形态候选 / TODO=待提取）
 * 映射：VA = uboot.bin 文件偏移 + 0x9DBFAC04（link==runtime）；gp = 0x9DC348CC。
 * 重要：多数 GOT 调用目标无栈序言（静态函数 IPA 约定/尾段共享）——
 *      直调必须复刻调用现场寄存器形态，见 shim.h 的 UBKK_CALL_* 宏（续做时补汇编 stub）。
 */
#ifndef VA_TABLE_H
#define VA_TABLE_H

#define UBKK_STRIDE_BASE   0x9DBFAC04u
#define UBKK_GP            0x9DC348CCu   /* 证据A */

/* ---- 证据 A：已证实 ---- */
#define VA_printf          0x9DC0D470u   /* printf(fmt,...)  322 现场带格式串 */
#define VA_vsprintf        0x9DC0D1B8u   /* vsprintf(buf,fmt,ap) */
#define VA_stdio_dispatch  0x9DC0D3E4u   /* stdio_devices[a0<3]->putc@+0x28 */
#define VA_memset          0x9DC1BCE8u   /* memset(dst,c,n) 填充环 + (buf,0,len) 形态 */
#define VA_getenv          0x9DC01F84u   /* getenv(name) 单串参数多现场 —— 2026-12-18 形态审计=中段错位，禁用（走本地 env 解析） */
#define VA_debug_stub      0x9DC1B350u   /* debug() 空桩（jr $ra），可直调吞参 */
#define VA_do_printenv     0x9DC0C8A0u   /* do_printenv —— 2026-12-18 双值均非序言（0x9DC0C870=nop 延迟槽），禁用（走行 cmd 字运行时指针） */
#define VA_strcmp          0x9DC1AD68u   /* strcmp(a,b) 69 现场（RE地图 §十五） */
/* net/eth.c 包装层（§十五 函数体实证；调用约定：$t9=入口后 jalr，gp-disp 序言） */
#define VA_eth_halt        0x9DC04700u   /* eth_halt() —— 2026-12-18 定谳错位（0x9DC04700=寄存器写中段），禁用；eth 走 vtable 直呼 */
#define VA_eth_send        0x9DC04758u   /* eth_send —— 同上错位禁用（0x9DC04758=nop 尾延迟槽） */
#define VA_eth_rx          0x9DC0478Cu   /* eth_rx —— 同上错位禁用 */
#define VA_eth_register    0x9DC04A20u   /* eth_register(dev) */
#define VA_eth_init        0x9DC04AECu   /* eth_init —— 同上错位禁用 */
#define VA_eth_devices     0x9DC2D2E4u   /* eth_device* 链头 */
#define VA_eth_current     0x9DC2D2E8u   /* eth_device* 当前 */
/* eth_device 布局：name@0x00 state@0x1c init@0x20 recv@0x24 send@0x28 halt@0x2c next@0x30 */

/* ---- 证据 B：调用形态候选（复核后转 A） ---- */
#define VA_puts            0x9DC1B0FCu   /* ×118 单串 —— 2026-12-18 形态审计=函数尾声错位，禁用（走 printf） */
#define VA_setenv          0x9DC0C58Cu   /* ×72 拷贝环+'='写入 —— 2026-12-18 形态审计=jalr 中段错位，禁用（走 run_command setenv） */
#define VA_timer_cluster0  0x9DC01008u   /* mfc0 Count×5+Compare×1 */
#define VA_timer_cluster1  0x9DC08298u   /* mfc0 Count×6 */
#define VA_timer_cluster2  0x9DC07E28u   /* mfc0 Count×2 */
#define VA_eth_bss_dev     0x9DC33FB0u   /* bss: 当前 eth_device*（运行时） */
#define VA_eth_vtable_site 0x9DC18D50u   /* lw $t9,4($v1); jalr 分发现场（供结构偏移逆推） */

/* ---- TODO：按 RE地图.md §十一提取 ---- */
#define VA_getc            0x00000000u
#define VA_putc            0x00000000u
#define VA_tstc            0x00000000u
#define VA_memcpy          0x00000000u
#define VA_memmove         0x00000000u
#define VA_strlen          0x00000000u   /* mini_libc 自带 */
#define VA_strncmp         0x00000000u   /* mini_libc 自带 */
#define VA_strcpy          0x00000000u
#define VA_strtoul         0x00000000u
#define VA_udelay          0x00000000u
#define VA_get_timer       0x00000000u
#define VA_get_ticks       0x00000000u
#define VA_malloc          0x00000000u
#define VA_free            0x00000000u
#define VA_calloc          0x00000000u
#define VA_realloc         0x00000000u
#define VA_setenv_final    0x00000000u
#define VA_run_command     0x00000000u
#define VA_do_reset        0x00000000u
#define VA_ctrlc           0x00000000u
#define VA_flush_cache     0x00000000u
#define VA_flash_read      0x00000000u
#define VA_flash_write     0x00000000u   /* uci ubootkit.write=1 才允许 */
#define VA_flash_erase     0x00000000u   /* uci ubootkit.write=1 才允许 */
#define VA_NetLoop         0x00000000u
#define VA_net_send_packet 0x00000000u   /* 可 shim→eth_send */
#define VA_net_set_udp_handler 0x00000000u  /* 自实现（载荷内部） */
#define VA_net_get_udp_handler 0x00000000u  /* 自实现（载荷内部） */
#define VA_string_to_ip    0x00000000u   /* 自实现（trivial） */

#endif

/* ===== 会话三新增（RE地图 §十六，均窄窗实证） ===== */
#define VA_find_cmd        0x9DC0CE38u  /* find_cmd_tbl 真入口=lui $gp,3 起完整 cpload 三式 ★★★
                                         * 2026-12-18 定谳：旧值 0x9DC0CE3C=入口+4（缺 lui→gp 乱值→数据中止→暖复位）
                                         * = 首启死点根因。入口 cpload 算得自 gp=0x9DC33CC8（逐 .o 不同，勿用 0x9DC348CC 推槽）。 */
#define VA_get_timer       0x9DC01198u  /* get_timer(base): CP0 Count/Compare 多窗展开+全局 0x9DC2D130 */
#define VA_udelay          0x9DC01224u  /* udelay(us): Count 忙等 us*160 tick */
#define VA_set_timer       0x9DC011F8u  /* set_timer(v): 窗计数=v+重臂 Compare */
#define VA_reset_timer     0x9DC0113Cu  /* reset_timer: 清窗计数+Compare=Count+0x27100 */
#define VA_cmd_table_base  0x9DC2CCF8u  /* &cmd_table[0] 指针（find_cmd 起点） */
#define VA_cmd_table_end   0x9DC2D118u  /* &cmd_table_end 指针（find_cmd 终点） */
#define VA_timer_window    0x9DC2D130u  /* u32 窗计数全局（get_timer 用） */
#define VA_eth_getdev      0x9DC047B8u  /* eth_getdev —— 同上错位禁用 */
#define VA_eth_by_name     0x9DC047E4u  /* eth_by_name(name) */
#define VA_ethprime_sel    0x9DC04868u  /* ethprime 选择 */
/* cmd_tbl 行 = 24B: name@0,max@4,rep@8,cmd@12,help@16,usage@20；行+12=handler 调用指针 */
#define CMDTBL_CMD_OFF     12

/* 厂商更新管线（§十六.4）: tftp_uboot 配方 = tftp 0xBE600000 FlashBootLoader_UBOOT.bin;
 * sf probe 0 0 0; sf erase 0xC00000 0x40000; sf write 0xBE600000 0xC00000 0x40000;
 * （0xBE600000=0x9E600000 uncached 别名）sqload 三参 [flash_addr][path][mem_addr];
 * 出厂默认 ip=192.168.15.2 server=192.168.15.254 gw=192.168.15.1 mask=255.255.255.0 */
