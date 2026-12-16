# WIXFBR-131 板级芯片与 OpenWrt 目标判断

## 信息来源和置信度

板上顶标由用户提供；未收到芯片近照、PCB 位号、原理图或走线照片。表中区分“顶标本身”“固件交叉印证”和“尚待板级验证”，不把日期码/批次码当作器件型号。

| 板上顶标 | 识别/可能职责 | 固件内交叉证据 | 置信度与待验证项 |
|---|---|---|---|
| `BCS5350-2` | Beceem BCS5350 WiMAX CPE 芯片；**当前最可能的主机/系统处理器平台** | U7/U9 包含分别命名为 NP/WP 的 2.6.29.4 内核；启动信息报告 MIPS 4KEc。大量 `drxvi314_{np,wp}.ko`、`veosm_{np,wp}.ko`、`bcm_gdma.ko`、`bcmlan.ko` 与 `BCS5350` 关联。Beceem 模块元数据把共享内存虚拟网卡描述为 BCS5350 driver。 | BCS5350 型号与 WiMAX 角色：高。作为跑大端 Linux 的主处理器：高概率，但 SoC 集成方式/NP-WP 物理执行单元和板级地址映射尚未从原理图确认。`-2` 是硅版本、封装还是产品后缀，未确认。 |
| `RT3050F` | Ralink RT3050 系列 SoC；在此板上**很可能被用作 iNIC/Wi-Fi 协处理器，而非主 OpenWrt 主机** | rootfs 有 `rt3052_iNIC.ko`（模块自述 `Ralink iNIC 802.11n WLAN MII driver`）、RT3052 无线配置和固件 `iNIC.bin` / `iNIC_ap.bin`；驱动字符串含 `MiiMasterMac`、iNIC 固件装载消息及 Beceem BCS5350 SDK 构建路径 `/home/daniel_juang/BCS5350/.../ralink_iNIC/module-v2.4.0.0/`。默认网络接口为 `ra0`。 | 型号/辅助 iNIC 角色：高。固件文件名写 RT3052，但板上顶标为 RT3050F，二者具体兼容版本和引脚连接仍需测量。不可仅凭它选择 `ramips/rt305x` 当作整机主 target。 |
| `AR8236-AL1A` | Qualcomm/Atheros AR8236 以太网交换芯片 | OpenWrt 的 legacy `ar8216`/`swconfig` 驱动支持 AR8236，控制总线为 MDIO。 | 芯片家族/可复用驱动：高。当前板上 CPU 端口、MDIO 地址、PHY/端口映射、RGMII/MII 模式与 VLAN 配置未知。OpenWrt 文档将 swconfig 标为 legacy；需在主线当前内核/target 配置中实测驱动，而不是臆造 DTS。 |
| `39E2527A` | 尚不能识别；可能是完整器件代码，也可能是批次/追溯标记。 | rootfs 未提供该器件型号；该顶标的精确网络查询没有找到可靠制造商数据表或可验证的 MPN 对应。 | 低/未知。需要带芯片周边电路的清晰照片、封装与引脚数、PCB 丝印位号、芯片与电源/总线/晶振/存储器的连接，才能判断其是否为 RAM、Flash、电源或其他器件。当前不将其记作 Flash/RAM。 |

## 为什么“看见 RT3050”不能直接得出 ramips 主机

U7/U9 用户空间 ELF 是大端 MIPS；内核版本字符串和启动信息指向 MIPS 4KEc，模块 `vermagic` 是 `MIPS32_R2 32BIT`。入口反汇编还发现 NP/WP 内核在 `load_address + 0x259c` 共用一个小 handoff stub：它读取 `0xbfc024fc`，与 `0x1d1ec0de` 比较；匹配时从 `0xbfc024f8` 取跳转目标，否则返回正常启动路径。U7/U9 的 NP/WP 对应入口及 stub 字节完全一致。这个条件跳转暗示有厂商启动/交接约定，但**不能**仅凭静态代码断定地址对应的具体硬件或协议；逐条解码见 `analysis/kernel-entry-disassembly.txt`。

与此同时，OpenWrt 的 SoC 资料把 RT3050 放在 `ramips` 目标，并列为 MIPS 24KEc；该 target 的常规设备画像不能自动等同于本固件里的大端 Beceem 执行环境。结合专门的 RT3052 iNIC MII 驱动和从 BCS5350 SDK 路径编译的证据，**最稳妥的工作假设是：Beceem BCS5350 是运行 NP/WP 固件的主平台，RT3050F 为通过 iNIC/MII 接入的无线子系统**。此为多源交叉推断，不是从芯片顶标单独推出的事实。

因此：

1. 不能拿 RT3050F 的 DTS/profile 当作 WIXFBR-131 整机 DTS，也不能直接把 WIXFBR-131 标成 `ramips/rt305x` 设备。
2. `rt3052_iNIC.ko` 是旧 2.6.29.4 厂商模块；其二进制固件包括 `iNIC.bin`（13,808 字节，含 ASCII `2.0.1.4` 与 `20090728`）和高熵 `iNIC_ap.bin`（392,429 字节）。这些已由 SHA-256 固定记录在下方清单。还不能据此说主线 `rt2800soc` 驱动能取代它：当前连接方式明确是厂商 iNIC/MII 模式，需验证固件上传协议、MII 主从关系、MAC 同步与数据路径。
3. `AR8236` 看起来有可复用的 OpenWrt AR8216 PHY/switch 驱动，但仍需要实机 MDIO/PHY ID 和端口拓扑；只知道交换芯片顶标不足以设置 CPU port、接口模式、VLAN 或端口编号。
4. 最危险的主线 bring-up 项转向 **BCS5350 平台**：CPU/SoC 初始化、时钟/复位/中断、RAM 布局、Beceem 私有 GDMA/共享内存、启动媒介与 MTD 分区、LED/reset GPIO。没有这些资料前不写猜测性 DTS 或可刷写分区表。

## 已记录的 RT3052 iNIC 产物

| 文件 | 来源路径 | 大小 | SHA-256 |
|---|---|---:|---|
| `rt3052_iNIC.ko` | `lib/modules/2.6.29.4/kernel/drivers/wifi/rt3052_iNIC.ko` | 127,004 | `ca0cb237f6a2cd5efd116dc28d6bf4b70ee7adb702f02072995396cb1bf8b184` |
| `iNIC.bin` | `etc/Wireless/RT3052/iNIC.bin` | 13,808 | `c6b632929615762218f170d9e5b3c82ae578c9f8e828eef2568aa445ef61ce72` |
| `iNIC_ap.bin` | `etc/Wireless/RT3052/iNIC_ap.bin` | 392,429 | `138e15d163b41ea26efd4417e132e19240d3d18b2802d7589df4d10d4ef397df` |
| `iNIC_e2p.bin_default` | `etc/Wireless/RT3052/iNIC_e2p.bin_default` | 512 | `589a20dfee844458ba4c9f36829b7f18f78c1325c247da523a25233bd06e2e4b` |

这些文件已包含在已提交的完整 rootfs 归档中；本仓库没有重复复制它们。分析只读，不加载驱动、运行固件或烧写设备。

## 下一步板级证据清单

- 从板面/芯片近照确认 BCS5350、RT3050、AR8236、`39E2527A` 的封装、位号、引脚 1 方向、所有顶标行和日期/批次码。
- 取得串口启动完整日志：两种 kernel 的 `CPU revision`、内存大小、`/proc/cmdline`、`/proc/mtd`、MDIO/PHY 探测与网卡注册信息；保护写 Flash/升级流程，不执行未知写入。
- 识别 RAM、NOR/NAND/SPI Flash 的明确 MPN 和容量；对照 U-Boot 环境与 Flash ID（脚本里会依据 `FLASHID` 选择 MXIC/Spanish JFFS2 镜像）。
- 用断电测量/原理图/逻辑分析确认 AR8236 的 MDIO 地址、CPU 端口和 MAC 接口；确认 RT3050 的 MII/iNIC 通道及加载固件入口。
- 反汇编 Beceem 内核和模块，重点追踪 SoC 寄存器、`shm_lock`/`bcm_memcpy_gdma`、`bcmflash_raw_*`、IRQ 和内存初始化；据此判断能否基于主线 MIPS 架构代码添加专用 SoC/platform 支持。

## 外部资料

- OpenWrt MediaTek/Ralink SoC 资料：<https://openwrt.org/docs/techref/hardware/soc/soc.mediatek>（列出 RT3050 与 ramips/RT305x 关系；仅用于区分其常规 target，不代表本机平台已支持）。
- OpenWrt `swconfig` 支持表：<https://openwrt.org/docs/techref/swconfig>（列出 `ar8216` 驱动支持 AR8236、MDIO 接法；文档同时说明 swconfig 属 legacy）。
- Beceem BCSx350 / BCS5350 CPE 公告：<https://www.prnewswire.com/news-releases/beceem-launches-new-4g-wimax-chip-with-unprecedented-performance-capabilities-88895267.html>。
- Beceem 采用 MIPS 4KEc 核的同期报道：<https://www.design-reuse.com/news/202517982-leading-provider-of-4g-mobile-wimax-semiconductors-taps-mips-technologies-processor-cores/>；本机内核 banner 是设备内直接证据，外部报道只作背景。
- AR8236 产品简介（第三方器件页，非制造商数据表）：<https://www.jotrin.com/product/parts/AR8236_AL1A>。正式电气规格仍应以原厂数据表/实测为准。
