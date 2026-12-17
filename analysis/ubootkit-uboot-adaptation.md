# uBootKit → WIXFBR-131 U-Boot 适配方案（中文）

> 目标（用户需求 2026-12-17）：**把 uBootKit 的功能适配进该设备的 U-Boot**
> （Beceem-5350 / U-Boot 1.3.4-svn1656），即 bootloader 层面的功能移植，
> 而不仅是 Linux 侧移植（后者已交付）。
>
> 状态：**阶段 A（侦察）完成**；阶段 B/C 见路线。所有工作在
> `openwrt-port/uboot-port/` 与本文件中跟踪。助手不写硬件；交付物为编程器文件。

## 一、侦察结论（2026-12-17，对 U7.bin 中 0xC00000-0xC40000 的 U-Boot 区反编译）

### 1.1 厂商 U-Boot 本体

| 项 | 值 |
|---|---|
| 版本 | U-Boot 1.3.4-svn1656 (Nov 3 2011) |
| 平台提示符 | `Beceem-5350 # ` |
| 处理器 | MIPS32 **大端**；代码链接基址 0x9DC00000（双段布局，详见 `analyze_uboot.py` 头注释） |
| 分区容量 | 256 KiB **全部占满**（最长 0xFF 空隙仅 10 字节）——无就地扩码空间 |
| 网络 | TFTP/BOOTP/DHCP/PING 可用（`Beceem ethernet` 驱动）；**无 httpd（无 Web）** |
| 存储 | `sf`（SPI NOR：probe/read/write/erase）、`BeceemFlash` MTD 驱动、`sqload`（从 squashfs 读文件） |
| 环境 | 双份 ENV（`USE ENV0/ENV1 flash address=…`，冗余切换）；默认 `bootcmd=run bootsfall`、`bootdelay=3`、`baudrate=115200` |
| 串口 | ttyS0 115200（内核 cmdline `console=ttyS0` 同源） |

### 1.2 启动契约（**移植时不得破坏**）

```
bootcmd=led_all on;bootmngr;run stage1;led_all off;run stage2
bootmngr  → 依据 boot_select(0|1) 选定 fs0/fs1，改写 stage1/stage2
stage1    → run bootargs_np; sqload <fs_off> /boot/uImageNP 0x9D400000;
            sqload <fs_off> /boot/macxvi350.bin 0xBFC00000      ← NP(WiMAX) 固件
stage2    → bootm 0x9CC00000 (WP 内核 uImageWP); go 0xBFC00000 (启动 NP 固件);
            bootm 0x9D400000 (NP 内核 uImageNP)
bootargs_{np,wp} = ${bootargs} ${root_{np,wp}} ${mtdparts} mem=${...} init=/init_{np,wp}
```

- `sqload` 从 **squashfs 内部**取 `/boot/uImage{WP,NP}`、`/boot/macxvi350.bin`
  （这三件在厂商 rootfs 中已被逐字节保留）。
- `gBeceemStopBoot`：厂商启动中止旗标（配合按键/恢复逻辑）。
- 内存划分：`np_mem`/`wp_mem`（内核 `mem=49M@438M`）；TFTP 缓冲 0xBE600000；
  WP 内核 0x9CC00000、NP 内核 0x9D400000、NP 固件入口 0xBFC00000。

### 1.3 已内建的 TFTP 刷写配方（= uBootKit「固件」功能的串口版）

| env 变量 | 作用 |
|---|---|
| `tftp_fs0` | TFTP root.squashfs → 擦写 fs0（0x00000000, 12 MiB） |
| `tftp_fs1` | 同上 → fs1（0x01000000，第二片 Flash） |
| `tftp_jffs2` | openwmx_Ulysses.jffs2 → 擦写 jffs2 配置区（0x00C40000, 0x140000） |
| `tftp_uboot` | FlashBootLoader_UBOOT.bin → 擦写 U-Boot 区（0x00C00000, 256K） |
| `tftp_dsd_env_cs` | dsd+env+cs 区更新配方 |
| 默认网络 | ipaddr=192.168.15.254, serverip=192.168.15.1, mask=255.255.255.0 |

### 1.4 uBootKit 的 U-Boot 侧（已取源码入 `openwrt-port/vendor/ubootkit-uboot/`）

uBootKit = **U-Boot 2016** + `net/httpd.c`（1067 行，内嵌 HTTP 服务器）+
`net/tcp.c`（1229 行）+ `failsafe/` 框架：

- `failsafe/failsafe.c`：httpd 实例 + 事件循环 + 命令注册；
- `failsafe/modules/`：sysinfo / env / mac / network / mibib / backup /
  upgrade / syslog / webterm / misc —— **共 10 个功能模块 ≈ uBootKit 全部功能**；
- `failsafe/fsdata/`：内嵌网页（index/env/mac/network/backup/settings/webterm/syslog/reboot）；
- 平台面：U-Boot 2016 标准 API + `ipq_api.h`（QSDK 专属：flash_probe/flash_read/
  flash_type/flash_info…）+ `eth_init/eth_halt` 网络驱动钩子。

## 二、功能对照矩阵（uBootKit × 本机 U-Boot）

| uBootKit 功能 | 本机现状 | 适配路径 |
|---|---|---|
| Web UI（浏览风格、入口） | **无 httpd** | 移植 `net/httpd.c`+`tcp.c`+`failsafe/`（核心工作量） |
| 系统信息页 | 串口 `printenv`/banner | `modules/sysinfo.c` 改造 |
| 环境变量编辑 | 串口 setenv/saveenv ✓ | `modules/env.c` 改造（映射到双 ENV0/ENV1） |
| 启动管理（槽位） | `bootmngr`+boot_select ✓ | `modules/misc.c` 对接 bootmngr |
| 固件上传/刷写 | TFTP 配方 ✓（非浏览器） | `modules/upgrade.c`：HTTP 上传 + sf 写入 |
| MAC 管理 | 部分（SROM 读取） | `modules/mac.c`（锁定项按安全契约保留说明） |
| 网络配置 | 串口 setenv ipaddr 等 | `modules/network.c` |
| 备份/恢复 | 无 | `modules/backup.c`（对 sf/BeceemFlash 适配） |
| Web 终端 | 串口控制台 | `modules/webterm.c` |
| 日志 | 无持久日志 | `modules/syslog.c`（环形缓冲实现） |
| MIBIB | 平台不适用 | 保留入口+说明（与 Linux 侧一致） |

## 三、路线（三阶段，风险递增）

### 阶段 A：侦察与保全（✅ 本阶段）
- [x] U-Boot 区反编译：布局/命令表/启动契约/TFTP 配方/网络默认值
- [x] uBootKit U-Boot 源码获取（failsafe/httpd/tcp，713 KB 入仓）
- [x] 本方案与 `analyze_uboot.py` 工具
- [ ] 活 ENV 提取（mtd6，双 ENV0/ENV1 地址）
- [ ] 反汇编恢复：UART 基址、SDRAM 初始化序列、`Beceem ethernet` 驱动边界、
      BeceemFlash 驱动寄存器序列（阶段 B 的原料）

### 阶段 B：内核外置的「failsafe 载荷」（中期，低风险试验）
厂商 U-Boot 无空闲空间，但具备 `loadb`/TFTP/`go` 能力。做法：
1. 以 **U-Boot 2016 (uBootKit 基) + 最小 BCS5350 板级包** 构建一个独立
   `failsafe.bin`（不替换主 U-Boot，仅在维护时经 `tftp …; go …` 载入 RAM 运行）；
2. 板级包需要的驱动按阶段 A 反汇编结论移植（UART/SDRAM/SPI/以太网）；
3. 验证通过后，可把 `bootsfall`（bootcmd 的变量）改为「启动失败/按住按键 →
   TFTP+go 进入 failsafe」的恢复链——**uBootKit 的 Web 功能由此首次进入
   bootloader 阶段**，且主 U-Boot 始终可救（未被替换）。

### 阶段 C：整体替换（远期，高风险，需用户明确授权）
将阶段 B 的 U-Boot 2016 全量构建（含 failsafe + bootmngr/sqload/led_all +
双域启动 + NP 固件加载）压缩至 ≤256 KiB，替换 mtd1 的 U-Boot 区。
**前置条件**：阶段 B 的全部驱动在真机验证；用户手握编程器与原始 U-Boot 备份
（`artifacts/openwrt-u7/U7-openwrt.bin` 的 0xC00000-0xC40000 段即原厂 U-Boot）。

### 安全边界（沿用项目总契约）
- 任何写闪存功能（升级/备份恢复/env 保存）默认关闭，显式确认后执行；
- setmac/MIBIB/全环境复位等锁定项保留入口并说明原因；
- 助手永不向硬件写入；交付物均为编程器文件（U-Boot 区域文件 + 16 MiB 全片）；
- 不修改任何厂商源码文件（新增文件方式工作）。

## 四、当前产物

| 路径 | 内容 |
|---|---|
| `openwrt-port/uboot-port/uboot.bin` | 从 U7.bin 提取的 U-Boot 区（0xC00000 起 256 KiB，参考件） |
| `openwrt-port/uboot-port/analyze_uboot.py` | 静态分析工具（布局/字符串/命令表） |
| `openwrt-port/vendor/ubootkit-uboot/` | uBootKit U-Boot 侧源码（failsafe+httpd+tcp 等 43 文件） |
| 本文件 | 适配方案与路线 |

## 五、后续行动（按序）

1. **反汇编深挖**（capstone）：UART 基址与 putc、SDRAM 初始化（start 段）、
   `Beceem ethernet` 初始化/收发边界、`BeceemFlash`（SPI）寄存器访问、
   ENV0/ENV1 物理地址、`bootmngr`/`sqload` 伪代码——输出 `uboot-port/RE-notes.md`。
2. **提取活 ENV**（从 U7.bin 的 env 分区 + fw_printenv 格式）。
3. **阶段 B 骨架**：`uboot-port/board-bcs5350/`（板级 Kconfig/头文件/驱动桩）、
   fetch+build 脚本（codeload u-boot-2016 + failsafe 补丁应用）。
4. 每步产物回仓；真机验证由用户执行（串口 115200 + TFTP 192.168.15.x）。
