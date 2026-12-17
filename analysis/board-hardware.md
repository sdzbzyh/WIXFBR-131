# WIXFBR-131 板级芯片与 OpenWrt 目标判断

## 信息来源和置信度

板上顶标和板级角色由用户确认；用户之前说明可用串口输出有限，现又提供了 U7 候选启动后的 NP Linux 只读终端信息。该次 `/proc/cmdline`、`/proc/mtd` 与 dmesg 证据见 [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md)：可确认当次逻辑 root 为 fs0、boot_select=0，并由内核枚举 BeceemFlash.0/1 两个 MTD 实例，但这不能替代 programmer 芯片 ID、完整读写范围或物理接线核验。用户补充的 PCB 观察确认 BCS5350 与 RT3050F 各自有一颗 RAM，RT3050F 无 Flash；此处按用户板级观察记录，暂未从原理图/实测独立复核 RAM MPN/容量或 Flash 连线。尚无芯片近照、PCB 位号、原理图或走线照片。`MGFS39E2527A-01` 按用户确认的完整型号记录为 Mitsubishi 2.5–2.7 GHz QFN-40 RF 功率放大器；其器件类别和型号在本分析中视为确定，不再列作待识别项。

| 板上顶标 | 识别/可能职责 | 固件内交叉证据 | 置信度与待验证项 |
|---|---|---|---|
| `BCS5350-2` | Beceem BCS5350 WiMAX CPE 芯片；**主 SoC（用户确认）** | U7/U9 包含分别命名为 NP/WP 的 2.6.29.4 内核；启动信息报告 MIPS 4KEc。大量 `drxvi314_{np,wp}.ko`、`veosm_{np,wp}.ko`、`bcm_gdma.ko`、`bcmlan.ko` 与 `BCS5350` 关联。Beceem 模块元数据把共享内存虚拟网卡描述为 BCS5350 driver。 | 芯片型号/主 SoC：用户实物确认；固件交叉证据强。SoC 集成方式、NP/WP 物理执行单元和地址映射仍待原理图/实机确认。`-2` 是硅版本、封装还是产品后缀，未确认。 |
| `RT3050F` | Ralink RT3050 系列 SoC；**附属芯片（用户确认）**，结合固件证据很可能承担 iNIC/Wi-Fi 子系统 | rootfs 有 `rt3052_iNIC.ko`（模块自述 `Ralink iNIC 802.11n WLAN MII driver`）、RT3052 无线配置和固件 `iNIC.bin` / `iNIC_ap.bin`；驱动字符串含 `MiiMasterMac`、iNIC 固件装载消息及 Beceem BCS5350 SDK 构建路径 `/home/daniel_juang/BCS5350/.../ralink_iNIC/module-v2.4.0.0/`。默认网络接口为 `ra0`。 | 附属芯片身份：用户确认；作为 iNIC/Wi-Fi 角色：固件强烈支持。文件名写 RT3052、顶标为 RT3050F，具体兼容版本和引脚连接仍需测量。不是整机主 target。 |
| `AR8236-AL1A` | Qualcomm/Atheros AR8236 以太网交换芯片 | OpenWrt 的 legacy `ar8216`/`swconfig` 驱动支持 AR8236，控制总线为 MDIO。 | 芯片家族/可复用驱动：高。当前板上 CPU 端口、MDIO 地址、PHY/端口映射、RGMII/MII 模式与 VLAN 配置未知。OpenWrt 文档将 swconfig 标为 legacy；需在主线当前内核/target 配置中实测驱动，而不是臆造 DTS。 |
| `MGFS39E2527A-01` | Mitsubishi MGFS39E2527A-01 2.5–2.7 GHz GaAs HBT RF 功率放大器，QFN-40；公开器件资料列出约 42 dB 增益、30 dBm/1 W 输出、6 V 供电和 2.85 V 参考。 | 按用户确认的完整料号 `MGFS39E2527A-01` 记录器件型号；器件频段与 WIXFBR-131 WiMAX 频段一致。固件 FCC 声明标注 2.5–2.7 GHz。`bin/adjust_power` 字符串显示功率数据按 band/PA1/PA2 区分并带 checksum。 | 器件类别与型号：确定（用户确认的完整料号及器件资料）；具体板上偏置网络、使能/功率控制引脚和 PA1/PA2 与该器件的物理对应仍需原理图或实测。它是 RF 前端而非 RAM/Flash；适配需保留 WiMAX 发射功率/校准链路，不把 PA 本身建模成普通网卡。 |

## Flash 更新器与射频数据边界

U7/U9 的 `bin/fwupgrade` 字节完全相同（SHA-256 `94cc36a33d30a9d7b7d74b62163f3764de3d29d87c0b3b0a1e65b8d9308d95a0`）。其静态反汇编显示 updater 按 `/proc/mtd` 标签定位设备，并包含擦除及原始写入路径；它的逻辑不能证明其它运行版本中的标签映射。用户提供的当前 U7 运行时 `/proc/mtd` 将 mtd5 标为 `dsd1`，故该次运行中的 `adjust_power` `/dev/mtd5` 引用对应 Linux 逻辑设备 `dsd1`；这不等于确定 DSD 内部格式、物理地址或其它版本映射。行为细节与安全边界见 [`flash-update-analysis.md`](flash-update-analysis.md)。

RT3052 iNIC 的模块层与 `msg_center` 用户态反汇编确认了加载参数 `miimaster=bcmlan`、从 EEPROM blob 偏移 4 取 MAC、准备 AP profile、校准 E2P 加载及 MII/RaCfg 路径。模块层分析见 [`inic-driver-analysis.md`](inic-driver-analysis.md)，用户态序列见 [`wifi-startup-analysis.md`](wifi-startup-analysis.md)，逐函数结果见 [`inic-driver-disassembly.txt`](inic-driver-disassembly.txt) 与 [`wifi-startup-disassembly.txt`](wifi-startup-disassembly.txt)。Beceem GDMA、WiMAX NP/WP 与 VEoSHM 模块的静态反汇编揭示 GDMA/SHM 私有 API、NP/WP 描述符复制/回调路径、固件文件下载与 read-back 检查，以及 Flash2.x/DSD 字段和 NVM checksum 校验。它们依赖 Beceem raw Flash/cache/SHM 接口；新的 Linux `/proc/mtd` 输出已确认当前 NP 启动中的逻辑标签映射，但仍不能据此还原 Beceem raw Flash 各 section 的物理含义或 PA1/PA2 接线。模块级限制见 [`beceem-platform-analysis.md`](beceem-platform-analysis.md)、[`veoshm-analysis.md`](veoshm-analysis.md) 和 [`bcmlan-analysis.md`](bcmlan-analysis.md)。

## 为什么“看见 RT3050”不能直接得出 ramips 主机

U7/U9 用户空间 ELF 是大端 MIPS；内核版本字符串和启动信息指向 MIPS 4KEc，模块 `vermagic` 是 `MIPS32_R2 32BIT`。入口反汇编还发现 NP/WP 内核在 `load_address + 0x259c` 共用一个小 handoff stub：它读取 `0xbfc024fc`，与 `0x1d1ec0de` 比较；匹配时从 `0xbfc024f8` 取跳转目标，否则返回正常启动路径。U7/U9 的 NP/WP 对应入口及 stub 字节完全一致。这个条件跳转暗示有厂商启动/交接约定，但**不能**仅凭静态代码断定地址对应的具体硬件或协议；逐条解码见 `analysis/kernel-entry-disassembly.txt`。

与此同时，OpenWrt 的 SoC 资料把 RT3050 放在 `ramips` 目标，并列为 MIPS 24KEc；该 target 的常规设备画像不能自动等同于本固件里的大端 Beceem 执行环境。用户已明确 BCS5350-2 是主 SoC、RT3050F 是附属芯片；固件中的 MIPS 4KEc 大端内核、BCS5350 模块族、RT3052 iNIC MII 驱动及 SDK 构建路径与此相符。**后续适配按 BCS5350 主 SoC、RT3050F 附属 iNIC/Wi-Fi 子系统推进**。这不等于已确认两颗芯片间的每根总线/管脚连接；仍须原理图或实机测量验证。

因此：

1. 不能拿 RT3050F 的 DTS/profile 当作 WIXFBR-131 整机 DTS，也不能直接把 WIXFBR-131 标成 `ramips/rt305x` 设备。
2. `rt3052_iNIC.ko` 是旧 2.6.29.4 厂商模块；其二进制固件包括 `iNIC.bin`（13,808 字节，含 ASCII `2.0.1.4` 与 `20090728`）和高熵 `iNIC_ap.bin`（392,429 字节）。这些已由 SHA-256 固定记录在下方清单。还不能据此说主线 `rt2800soc` 驱动能取代它：当前连接方式明确是厂商 iNIC/MII 模式，需验证固件上传协议、MII 主从关系、MAC 同步与数据路径。
3. `AR8236` 看起来有可复用的 OpenWrt AR8216 PHY/switch 驱动，但仍需要实机 MDIO/PHY ID 和端口拓扑；只知道交换芯片顶标不足以设置 CPU port、接口模式、VLAN 或端口编号。
4. 最危险的主线 bring-up 项转向 **BCS5350 平台**：CPU/SoC 初始化、时钟/复位/中断、完整 RAM 视图、Beceem 私有 GDMA/共享内存、启动媒介与物理 Flash/MTD 写入映射、LED/reset GPIO。虽然当前 U7 运行时逻辑 MTD 表已采集，仍没有足够证据制作可刷写分区表或猜测 DTS。

## 已记录的 RT3052 iNIC 产物

| 文件 | 来源路径 | 大小 | SHA-256 |
|---|---|---:|---|
| `rt3052_iNIC.ko` | `lib/modules/2.6.29.4/kernel/drivers/wifi/rt3052_iNIC.ko` | 127,004 | `ca0cb237f6a2cd5efd116dc28d6bf4b70ee7adb702f02072995396cb1bf8b184` |
| `iNIC.bin` | `etc/Wireless/RT3052/iNIC.bin` | 13,808 | `c6b632929615762218f170d9e5b3c82ae578c9f8e828eef2568aa445ef61ce72` |
| `iNIC_ap.bin` | `etc/Wireless/RT3052/iNIC_ap.bin` | 392,429 | `138e15d163b41ea26efd4417e132e19240d3d18b2802d7589df4d10d4ef397df` |
| `iNIC_e2p.bin_default` | `etc/Wireless/RT3052/iNIC_e2p.bin_default` | 512 | `589a20dfee844458ba4c9f36829b7f18f78c1325c247da523a25233bd06e2e4b` |

这些文件已包含在已提交的完整 rootfs 归档中；本仓库没有重复复制它们。`bin/adjust_power` 的静态字符串还可见：以 `/dev/mtd5` 为输入源，临时处理 `dsd_temp.bin`/`dsd_temp2.bin`，列出 `band0`/`band1` 的总功率以及 `PA1`/`PA2` 单独值和 checksum，并更新配置键 `wimax_current_max_tx_power`。这说明出厂用户空间存在射频功率校准/调整路径，但不能据此推断 mtd5 的分区用途、大小或布局，也不能证明器件到 PA1/PA2 的具体板级连接。分析只读，不加载驱动、运行固件或烧写设备。

## 仍缺少的板级事实（适配阻塞项）

- 现有工作区没有板面照片、原理图、U-Boot 环境转储或 RAM/主 Flash 的明确 MPN/容量。用户提供的 PCB 观察已确认两颗 SoC 各有独立 RAM，且 RT3050F 无 Flash；具体 RAM 型号/容量、BCS5350 侧 Flash 器件与容量仍未确认。用户提供的当前 U7 运行日志已给出该次 NP Linux 可见的 CPU revision、49 MiB 内存命令行/用户定义范围和逻辑 MTD 分区表；这些只描述当次 CPU/内核视图，不用于推导另一颗 RAM 的容量或两颗 RAM 的映射，也不等同于物理芯片识别。

- 因此 AR8236 的 MDIO 地址、CPU 端口/MAC 接口，RT3050F 的 MII/iNIC 实际引脚/时序，BCS5350 的 memory map/IRQ/clock/reset，以及 RF 偏置和 PA1/PA2 对应关系仍未知。需由已有板级资料或后续可用的实测事实补足；不在本仓库中猜测。
- 已继续静态反汇编 Beceem GDMA 模块，明确其中固定地址、descriptor/FIFO 算术、IRQ/tasklet 与 shm/cache API；结果见 [`beceem-platform-analysis.md`](beceem-platform-analysis.md)。这推进了软件适配边界，但无法替代硬件 register map。
- Flash ID 选择 MXIC/Spanish JFFS2 说明固件有相关选择逻辑。当前 U7 Linux 运行时报告了 MTD 标签和分区范围，并由驱动输出一组 ID 字节；这仍不足以独立识别 Flash 料号/实际编程器芯片对应关系、完整覆盖范围或安全恢复路径。

## 外部资料

- OpenWrt MediaTek/Ralink SoC 资料：<https://openwrt.org/docs/techref/hardware/soc/soc.mediatek>（列出 RT3050 与 ramips/RT305x 关系；仅用于区分其常规 target，不代表本机平台已支持）。
- OpenWrt `swconfig` 支持表：<https://openwrt.org/docs/techref/swconfig>（列出 `ar8216` 驱动支持 AR8236、MDIO 接法；文档同时说明 swconfig 属 legacy）。
- Beceem BCSx350 / BCS5350 CPE 公告：<https://www.prnewswire.com/news-releases/beceem-launches-new-4g-wimax-chip-with-unprecedented-performance-capabilities-88895267.html>。
- Beceem 采用 MIPS 4KEc 核的同期报道：<https://www.design-reuse.com/news/202517982-leading-provider-of-4g-mobile-wimax-semiconductors-taps-mips-technologies-processor-cores/>；本机内核 banner 是设备内直接证据，外部报道只作背景。
- AR8236 产品简介（第三方器件页，非制造商数据表）：<https://www.jotrin.com/product/parts/AR8236_AL1A>。正式电气规格仍应以原厂数据表/实测为准。
- MGFS39E2527A 产品规格汇总（第三方，列出 2.5–2.7 GHz、约 1 W RF PA）：<https://www.everythingrf.com/products/microwave-rf-amplifiers/mitsubishi-electric-us-inc/567-347-mgfs39e2527a>。
- MGFS39E2527A-01 数据表索引（第三方镜像索引，标注 40-pin QFN；用于规格交叉参考，板上型号按用户确认的完整料号 `MGFS39E2527A-01` 记录）：<https://www.searchdatasheet.com/CS_CD639E25-datasheet.html>。
