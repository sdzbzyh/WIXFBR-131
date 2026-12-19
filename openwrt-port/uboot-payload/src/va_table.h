/* va_table.h — uBootKit 载荷 → 厂商 U-Boot 符号直通表  v4（2026-12-19 真映射定谳版）
 *
 * ════════════════════════════════════════════════════════════════════════
 * 映射定谳（2026-12-18 实机四字锚 + gp 代数双锚，2026-12-19 复核收口）：
 *   真映射  VA = U7.bin 偏移 + 0x9CFFA958
 *   单 gp   0x9DC34620（各 .o cpload 值均收敛于此：printf 0x9DC0D470+0x271B0、
 *           find_cmd 0x9DC0CB90+0x27A90、eth 簇 0x9DC04454+0x301CC … 全吻合）
 *   旧基 0x9D000000 / RE 基 0x9CFFAC04 全部作废（RE 全表 VA 恒偏 +0x2AC）。
 *
 * 证据链：
 *   · 锚1 实机 0x9DC0CE38 四字（0x24630001 0x10000016 0x26b3ffff 0x8e020000）
 *     在 U7.bin 唯一命中 0xC124E0 → D = 0x9DC0CE38-0xC124E0 = 0x9CFFA958
 *   · 锚2 find_cmd 真入口（file 0xC0CE38）序言三式 cpload 算得 gp=0x9DC34620
 *     = 实机捕获 gp 精确吻合
 *   · 锚3 printf 真身（file 0xC12B18=VA 0x9DC0D470）教科书序言（变参帧
 *     0x448+va_list 区+GOT 取 vsprintf），cpload 同样收敛 0x9DC34620
 *
 * find_cmd 机理（0x9DC0CB90 全身逐句实证 = u-boot-1.3.4 find_cmd）：
 *   strchr(name,'.') → len=p-name 否 strlen(name)；gp-0x7964=表起点槽、
 *   gp-0x7ce8=表终点槽；24B 行遍历 strncmp 前缀 + strlen 精确双判；
 *   唯一命中 xori $s1,1 / movz 折叠返回行指针，否则 NULL。
 *   行布局 24B: name@0,maxargs@4,repeatable@8,cmd@12,usage@16,help@20。
 *
 * eth 机理（0x9DC04454 起 8 函逐句实证）：
 *   dev* 双级寻址：槽 0x9DC2C63C（gp-0x7fe4）→ SB 锚，dev* 存于 SB-0x2D18，
 *   链头（list head）存于 SB-0x2D1C。eth_register: state@0x1c=0, next@0x30。
 *   分发偏移（签名铁证）：init@0x20(dev,bd)｜send@0x24(dev,pkt,len)｜
 *   recv@0x28(dev)｜halt@0x2c(dev)（halt 后 state@0x1c=1）。
 *   注意：旧记 RE 笔误 send/recv 偏移互换，v4 已按真身改正。
 *
 * 调用纪律（vacall.h）：$t9=入口后 jalr（cpload 自纠 gp）、gp=厂商 gp、
 * 0x10/0x18($sp) 双槽放 gp 副本、s0-s7/fp/ra 全保存。
 * ════════════════════════════════════════════════════════════════════════
 */
#ifndef VA_TABLE_H
#define VA_TABLE_H

/* ---- 真映射（2026-12-18/19 双锚+全身实证） ---- */
#define UBKK_STRIDE_BASE   0x9CFFA958u   /* VA = U7off + 此值（旧 0x9DBFAC04/0x9D000000 作废） */
#define UBKK_GP            0x9DC34620u   /* 厂商单 gp（cpload 收敛值=实机捕获值） */

/* ---- 证据 A：已证实（可直呼/可直读） ---- */
#define VA_printf          0x9DC0D470u   /* printf(fmt,...) 实机两次正确印出+真身序言吻合 ★ */
#define VA_find_cmd        0x9DC0CB90u   /* find_cmd(name)→行指针 2026-12-19 全身逐句定谳 ★
                                          * 旧值 0x9DC0CE38/0x9DC0CE3C 均非入口（中段/错映），
                                          * = v3 首启死点根因；呼法 vacall1(VA_find_cmd, name) */

/* find_cmd 表界槽（gp-0x7964 / gp-0x7ce8，gp=0x9DC34620 代数定址） */
#define VA_CMDTBL_START_SLOT  0x9DC2CCBCu   /* 槽值=&cmd_table[0]（行起点指针） */
#define VA_CMDTBL_END_SLOT    0x9DC2C938u   /* 槽值=&cmd_table_end（行终点指针） */

/* eth 双级寻址（0x9DC04454 簇实证） */
#define VA_ETH_SB_SLOT        0x9DC2C63Cu   /* 槽值=SB 锚地址（gp-0x7fe4） */
#define ETH_CUR_OFF           (-0x2D18)     /* [SB-0x2D18] = eth_device* 当前 */
#define ETH_LIST_OFF          (-0x2D1C)     /* [SB-0x2D1C] = eth_device* 链头 */

/* eth_device 布局（分发现场+register/halt 写位实证）：
 *   state@0x1c｜init@0x20｜send@0x24｜recv@0x28｜halt@0x2c｜next@0x30
 *   enetaddr@0x38 为 RE 旧注记（仅作 MAC 兜底读取，零值守卫） */
#define ETH_INIT_OFF   0x20
#define ETH_SEND_OFF   0x24
#define ETH_RECV_OFF   0x28
#define ETH_HALT_OFF   0x2c
#define ETH_STATE_OFF  0x1c
#define ETH_NEXT_OFF   0x30

/* ---- cmd_tbl 行 = 24B（find_cmd 真身实证） ----
 * name@0,maxargs@4,repeatable@8,cmd@12,usage@16,help@20；行+12=handler 行式指针
 * handler 签名 int(row, flag, argc, argv)（u-boot 惯例，行首参=行指针） */
#define CMDTBL_CMD_OFF        12
#define CMDTBL_NAME_OFF       0

/* ---- 证据 B：直呼候选（未全身复核，一律不入 v4 调用面） ---- */
#define VA_vsprintf        0x00000000u   /* 未复核禁用（旧 0x9DC0D1B8=RE 错映产物） */
#define VA_stdio_dispatch  0x00000000u   /* 未复核禁用 */
#define VA_memset          0x00000000u   /* 自带 mini_libc */
#define VA_getenv          0x00000000u   /* 禁用（走本地 env 解析） */
#define VA_debug_stub      0x00000000u   /* 未复核禁用 */
#define VA_do_printenv     0x00000000u   /* 禁用（走行 cmd 字运行时指针） */
#define VA_strcmp          0x00000000u   /* 自带 mini_libc */
#define VA_eth_halt        0x00000000u   /* 禁用（eth 走 vtable 直呼） */
#define VA_eth_send        0x00000000u   /* 同上 */
#define VA_eth_rx          0x00000000u   /* 同上 */
#define VA_eth_register    0x00000000u   /* 同上 */
#define VA_eth_init        0x00000000u   /* 同上 */
#define VA_eth_devices     0x00000000u   /* 禁用（走 ETH_LIST_OFF 双级寻址） */
#define VA_eth_current     0x00000000u   /* 禁用（走 ETH_CUR_OFF 双级寻址） */
#define VA_puts            0x00000000u   /* 禁用（走 printf("%s\n")） */
#define VA_setenv          0x00000000u   /* 禁用（走命令表 setenv 行派发） */
#define VA_timer_cluster0  0x00000000u
#define VA_timer_cluster1  0x00000000u
#define VA_timer_cluster2  0x00000000u
#define VA_eth_bss_dev     0x00000000u   /* 禁用（0x9DC33FB0=RE 错映产物；走双级寻址） */
#define VA_eth_vtable_site 0x00000000u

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
#define VA_udelay          0x00000000u   /* 禁直呼（硬件写环）；CP0 自实现 */
#define VA_get_timer       0x00000000u   /* 禁直呼（硬件写环） */
#define VA_get_ticks       0x00000000u
#define VA_malloc          0x00000000u
#define VA_free            0x00000000u
#define VA_calloc          0x00000000u
#define VA_realloc         0x00000000u
#define VA_setenv_final    0x00000000u
#define VA_run_command     0x00000000u   /* 不存在直呼；run_command=netglue 自实现（find_cmd 行派发） */
#define VA_do_reset        0x00000000u
#define VA_ctrlc           0x00000000u
#define VA_flush_cache     0x00000000u
#define VA_flash_read      0x00000000u
#define VA_flash_write     0x00000000u   /* uci ubootkit.write=1 才允许 */
#define VA_flash_erase     0x00000000u   /* uci ubootkit.write=1 才允许 */
#define VA_NetLoop         0x00000000u
#define VA_net_send_packet 0x00000000u   /* 可 shim→eth send vtable */
#define VA_net_set_udp_handler 0x00000000u  /* 自实现（载荷内部） */
#define VA_net_get_udp_handler 0x00000000u  /* 自实现（载荷内部） */
#define VA_string_to_ip    0x00000000u   /* 自实现（trivial） */
#define VA_get_timer_LEGACY 0x00000000u
#define VA_set_timer       0x00000000u
#define VA_reset_timer     0x00000000u
#define VA_cmd_table_base  0x00000000u   /* 由 VA_CMDTBL_START_SLOT 实证取代 */
#define VA_cmd_table_end   0x00000000u   /* 由 VA_CMDTBL_END_SLOT 实证取代 */
#define VA_timer_window    0x00000000u
#define VA_eth_getdev      0x00000000u   /* 禁用（eth 走双级寻址+vtable） */
#define VA_eth_by_name     0x00000000u
#define VA_ethprime_sel    0x00000000u

/* 厂商更新管线（§十六.4）: tftp_uboot 配方 = tftp 0xBE600000 FlashBootLoader_UBOOT.bin;
 * sf probe 0 0 0; sf erase 0xC00000 0x40000; sf write 0xBE600000 0xC00000 0x40000;
 * （0xBE600000=0x9E600000 uncached 别名）sqload 三参 [flash_addr][path][mem_addr];
 * 出厂默认 ip=192.168.15.2 server=192.168.15.254 gw=192.168.15.1 mask=255.255.255.0 */

#endif
