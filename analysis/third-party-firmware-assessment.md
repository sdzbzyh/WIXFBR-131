# CLEAR Hub Express (WIXFBR-131) 第三方固件适配评估

## 结论先行

**目前没有找到可确认直接刷入 WIXFBR-131 的第三方预编译固件。** 最接近的公开代码参考是旧的 OpenWrt 衍生仓库 [`jhbsz/LC4`](https://github.com/jhbsz/LC4)，但现有证据显示它提供的是 Beceem WiMAX **USB dongle** 软件包，而不是 CLEAR Hub Express 的板级支持。不能把该仓库构建出的镜像直接刷入这台设备。

短期最现实的路径是以当前 U7/U9 原厂固件为基线，做受控的用户空间修改；如果目标一定是换 OpenWrt，则需先做 BCS5350 主平台与 RT3050F 附属 iNIC 的板级移植项目，而不是套用现成 target/image。当前静态分析已把 boot/NP-WP handoff、GDMA/共享内存、RT3052 iNIC 私有链路、升级器擦写调用和 RF 校准工具推进到函数级；仍不能生成安全可刷的替代镜像，因为缺少硬件资源映射、源码/构建目标和确认过的恢复/Flash 布局。

## 设备识别（来自本仓库镜像）

- `www/FCC_Statement.pdf` 的页面文本写明：`CLEAR Hub Express (WIXFBR-131 WiMAX/WiFi RSU)`；同一声明写有 2.5–2.7 GHz、5/10 MHz 带宽。
- 根文件系统的 `/etc/issue` 显示 `Linux on Alta`；启动日志显示 U-Boot 1.3.4、MIPS 4KEc、128 MiB DRAM、16 MiB Flash、Linux 2.6.29.4。
- 两份根文件系统都含 `/boot/macxvi350.bin`、WP/NP 双内核和 Beceem/WiMAX 用户空间组件；`macxvi350.bin` 在 U7/U9 中完全相同。
- 一个社区设备资料条目把 WIXFBR-131 标作 Gemtek，并称 CPU 为 BCS5200、Wi-Fi 为 RT3070L；该条目未给出硬件版本或实测记录，因此**只作待验证线索，不作为兼容性结论**。

## 检查到的候选

### OpenWrt 衍生仓库 `jhbsz/LC4`：可参考，不可直接刷

仓库：<https://github.com/jhbsz/LC4>（GPL-2.0，最近可见提交在 2019 年）。它包含：

- `package/beceemwimax/Makefile`，包描述明确是 **“Beceem WiMAX USB dangle driver”**；打包的是 Beceem 用户态程序、证书、配置和 `macxvi200.bin`。
- `package/beceemcscm/Makefile`，用于 Beceem CSCM/EAP 用户态软件。
- `target/linux/generic-2.6/patches-2.6.26/` 下有 Beceem/drxvi314 相关内核补丁。
- 仓库目标列表中没有 `WIXFBR-131` / CLEAR Hub Express 专用 target；这些 Beceem 包是通用 USB modem 路径，不证明支持设备内置的 WiMAX 子系统。

与本设备的关键差异：

1. 本设备固件有 `macxvi350.bin`；候选包安装 `macxvi200.bin`。这两者不能因为名称相似就互换。
2. 候选包面向 USB dongle；本设备启动日志是从根文件系统加载板载 `/boot/macxvi350.bin` 到 `0xBFC00000`，并启动独立 WiMAX processor。
3. 候选代码的相关内核补丁目录为 Linux 2.6.26；设备运行 2.6.29.4，而且还依赖原厂 `drxvi314_*`、`veosm_*` 等模块。内核 ABI、板级总线和二进制模块均未证明兼容。
4. 即使能用该源码构建 MIPS 用户态，也缺少本板的 flash/MTD 布局、GPIO/LED、无线校准、升级包头/校验和恢复流程。

因此它是**研究 Beceem 软件栈和 OpenWrt 打包方式的参考资料**，不是推荐刷入的固件。

### 公开 Beceem USB 驱动源码：可参考通用协议，不能替代本板 transport/BSP

额外检查了两个可见 GitHub 仓库，并固定到检查时的提交：

- [`mdminhazulhaque/bcm-wimax-dkms`（`e6310ccd`）](https://github.com/mdminhazulhaque/bcm-wimax-dkms/tree/e6310ccd60f8ae55cfd28b42d433672df6d4a5c6)：README 说明其模块源自 Linux 3.18.53 的 `bcm_wimax`。[`InterfaceInit.c`](https://github.com/mdminhazulhaque/bcm-wimax-dkms/blob/e6310ccd60f8ae55cfd28b42d433672df6d4a5c6/InterfaceInit.c) 包含 USB device ID 表、USB probe/disconnect、USB URB 分配及 endpoint 处理；Rx/Tx 源码使用 USB bulk pipe 和 URB。GitHub 仓库未识别出明确 license，因此不能假设可直接再发布或移植其代码。
- [`shahratin/drxiv314-x64`（`2066778e`）](https://github.com/shahratin/drxiv314-x64/tree/2066778e63e8bdd27c6c7d15367d9b09e6d19ec4)：README 明确标为 ZTE AX226、i386/x86_64 USB modem；[`Makefile`](https://github.com/shahratin/drxiv314-x64/blob/2066778e63e8bdd27c6c7d15367d9b09e6/Makefile) 选择 `Interface/usb/`，仓库附带 `macxvi200.bin`，不是设备固件中的 `macxvi350.bin`。仓库标注 AGPL-3.0。

这些源码有助于参考通用 Beceem WiMAX host/MAC 代码和协议背景，但其外部接口是 USB；本机固件则由 BCS5350 装载 `macxvi350.bin` 并启动板载 WiMAX processor，且依赖私有 GDMA/SHM/NP-WP 服务。没有证据表明 USB transport 能替代本板内部 host/firmware transport，也没有发现这两个仓库提供 BCS5350 BSP、register map 或 WIXFBR-131 target。可参考不等于可直接复用；移植前还需独立核对代码版本、内核 ABI 与许可。

### WIXFBR-117 / WIXFBR-131 社区资料：不足以证明共用固件

检索到的社区设备条目声称 WIXFBR-117 与 WIXFBR-131 属相近系列，但资料标注为未测试/驱动待做，没有可用固件或板级代码。即使共享芯片，也仍可能存在不同的 WiMAX RF 校准、Flash map、无线前端和 bootloader 数据；不能据此刷入 WIXFBR-117 固件。

## 推荐方案

| 路径 | 适配判断 | 建议 |
|---|---|---|
| 直接刷公开的 OpenWrt/LC4 镜像 | **不建议 / 未证明兼容** | 不要试刷；没有 WIXFBR-131 target，也没有完整板级支持证据 |
| 基于 U7/U9 做轻量用户空间修改 | **相对最可行，但仍须先有备份/恢复方案** | 保留原内核、模块、`macxvi350.bin` 与校准数据；在离线副本上改包并核对文件系统/镜像边界。U7 当前运行的 Linux `/proc/mtd` 逻辑映射已采集，updater 会按标签匹配并存在擦除/分块写入路径；但 programmer 文件到物理 Flash 的对应、写入调用参数与包级校验仍未知，不能把静态分析当作可刷写流程。 |
| 把 LC4/OpenWrt 移植到本机 | **长期平台移植；现阶段无法产出可刷镜像** | 先确认 BCS5350 的内核入口/内存映射/IRQ/时钟复位和私有 GDMA+NP/WP shared-memory 协议，再重建 RT3050F iNIC MII/RaCfg、AR8236 拓扑和射频校准保留路径；需要可构建内核树、板级资料、Flash 布局和验证过的恢复路径。专有 WiMAX blob 与闭源模块许可仍需单独处理。 |

## 适配步骤与当前状态

1. **固定机型边界（已完成）**：按用户确认，BCS5350-2 是主 SoC，RT3050F 是附属芯片；PCB 观察显示二者各有独立 RAM、RT3050F 无 Flash；PA 完整型号记录为 `MGFS39E2527A-01`。RAM 器件规格及主 Flash 连接仍待运行时/板级资料确认。不再把 RT305x 当作整机主 target。
2. **恢复启动链（静态完成）**：已核对 U7/U9 的 NP/WP Linux 2.6.29.4 镜像和相同 handoff stub；逐字节差异检查确认 NP 157 字节、WP 140 字节差异落在少量构建/版本/日期字符串附近，但不证明代码语义或配置相同。结果见 [`boot-architecture.md`](boot-architecture.md)、[`kernel-entry-disassembly.txt`](kernel-entry-disassembly.txt) 与 [`kernel-payload-comparison.txt`](kernel-payload-comparison.txt)。NP/WP 的启动参数、共享内存生产者及完整引导控制仍不全。
3. **描出闭源私有接口（静态推进）**：iNIC MII/RaCfg 函数及 `msg_center` 用户态加载/E2P/profile 序列见 [`inic-driver-analysis.md`](inic-driver-analysis.md) 与 [`wifi-startup-analysis.md`](wifi-startup-analysis.md)；GDMA/SHM 及 VEoSHM NP/WP 描述符、复制、IRQ/tasklet 与 cache/shm 调用见 [`beceem-platform-analysis.md`](beceem-platform-analysis.md) 和 [`veoshm-analysis.md`](veoshm-analysis.md)；BCS5350 LAN/AR8236 私有 MDIO host 与 MII master 关系见 [`bcmlan-analysis.md`](bcmlan-analysis.md)。这界定了重写范围，但没有 register map 和共享内存协议说明，不能安全实现寄存器驱动。
4. **约束更新与 RF 校准风险（静态完成到可见路径）**：`fwupgrade` 按 `/proc/mtd` 标签解析设备，并含 erase/write 路径；`adjust_power` 引用 `/dev/mtd5`、DSD 临时文件、band0/band1 和 PA1/PA2 配置。用户空间 updater/校准工具分析见 [`flash-update-analysis.md`](flash-update-analysis.md)；U7 当前运行日志将 mtd5 标为 `dsd1`，但 Beceem NP/WP 模块中 Flash2.x/DSD layout section 与 Linux DSD 分区的内部偏移/格式关系仍未知。当前运行的逻辑 MTD 表已记录，programmer 原始文件映射、芯片身份、完整覆盖范围、写入参数/包验证和物理恢复路径仍未闭合；任何校准区都按设备关键数据处理，不得覆盖或假设可重建。
5. **取得构建/板级条件（阻塞，未能从当前归档完成）**：需要可信的 BCS5350 source/config 或可验证的构建基线、MIPS 工具链与板级 register/memory/IRQ 资料；还需 RT3050F MII wiring/时序与 AR8236 MDIO/port map。NP/WP raw kernel 未发现标准 Linux `IKCFG_ST`/`IKCFG_ED` 内嵌配置标记，探测记录见 [`kernel-config-probe.txt`](kernel-config-probe.txt)；这只能说明标准 IKCONFIG 容器未检出，不能排除外部配置、厂商私有存储格式或原始 BSP。另对 U7/U9 rootfs tar 成员按明确后缀清单扫描，均未发现 `.c`/`.h`/DTS/Kconfig/Makefile 等源代码或内核构建描述候选，结果见 [`build-source-probe.txt`](build-source-probe.txt)；这只描述固件 rootfs 内没有该类文件，不代表外部厂商资料不存在。若无额外可信资料，单靠当前二进制不能做成可信主线 target。
6. **核实内核模块源代码与许可（未闭合）**：现有 ELF `.modinfo` 中，`led_gpio.ko`、`si3217x.ko` 标注 `All rights reserved`；`drxvi314_*`、`veosm_*`、`bcm_gdma.ko` 等标注 `GPL`；`bcmlan.ko`、`rt3052_iNIC.ko`、`rwmem.ko`、`mirrorDrv.ko` 等没有 `license` 字段。元数据只记录二进制自述，不构成独立的版权/许可证明；移植或发布前仍需取得对应源码、版权声明和可核验许可。详细 ELF 元数据见 [`elf-inventory.json`](elf-inventory.json)。
7. **验证恢复途径（阻塞，不做写入）**：需要准确 Flash map、可完整备份/还原设备唯一数据，以及已验证的串口/JTAG/boot fallback。当前设备串口输出已全部提供且极其有限；本工作不要求补交日志，也不运行固件/模块、不执行未知写入、不试刷。

**阶段结论 / Go-No-Go：**

- **GO：可以立项做 WIXFBR-131 专用 OpenWrt 移植。** 架构、U7/U9 固件、NP/WP、Beceem GDMA/VEoSHM 和 RT3050F iNIC 用户态/驱动链已有足够证据划定工作包；iNIC 的 `msg_center` 加载命令、`miimaster=bcmlan`、EEPROM/MAC/profile 准备链现已函数/字符串级定位。不能套用 RT305x 整机 target，也没有可直接刷入的现成镜像。
- **NO-GO：不能声称已完成 OpenWrt 适配或有可安全刷写的 OpenWrt 镜像。** 用户已报告 U7 串口 shell 候选进入 NP Linux，并提供当前 `/proc/mtd` 逻辑表；但仍没有 BCS5350 BSP/kernel source/config、可构建 target、完整 SoC memory/IRQ/resource map、programmer 文件到物理 Flash 的写入映射和验证恢复路径。按用户确认，U7/U9 是两份编程器从设备读出的镜像；每份都含 NP 与 WP 内核，软件 build banner 分别为 2013 与 2011；**U7 是主用且当前运行的固件，U9 是备用固件**。角色来自用户确认，编程器芯片 ID、地址范围/是否整片覆盖和物理 Flash/分区映射仍未独立核验。U7 的 build banner 较新与当前运行 U7 是两种不同证据，后者按用户明确说明记录。闭源 2.6.29.4 模块不等于现代 OpenWrt ABI 可用；Flash、校准数据与恢复风险仍未闭合。串口 shell 离线候选、`inittab_shell` 的无认证 root `ash` 风险，以及为何不能把 U7/U9 直接当作可全片回写的 programmer 镜像，见 [`serial-access-plan.md`](serial-access-plan.md)。
- **现实推进顺序：** 先取得或重建 BCS5350 可启动内核/BSP基础，再拆出 GDMA/VEoSHM 平台 service，随后接入 RT3050F MII/RaCfg iNIC、AR8236 switch 与 WiMAX/校准组件；每一阶段只做静态/离线构建检查，先不刷机。串口诊断按 [`serial-access-plan.md`](serial-access-plan.md) 的防写入条件执行，不能为了多拿日志触发未知的 Flash/E2P 持久化路径。

因此准确的肯定是：**我们可以开始并有明确路线适配 OpenWrt；目前还不能保证能够成功启动，更不能说已可刷。**

## 来源与证据强度

- 强证据：本仓库的 FCC 声明、原始 U7/U9、内核启动日志、通过 CRC 验证的 U-Boot images、Actions 中 `unsquashfs` 的成功解包记录。
- 公开代码参考：[`jhbsz/LC4`](https://github.com/jhbsz/LC4)，尤其是 [`package/beceemwimax/Makefile`](https://github.com/jhbsz/LC4/blob/6cdd53f2c112c47485fe4ad73feec91b789e09f5/package/beceemwimax/Makefile) 与 [`package/beceemcscm/Makefile`](https://github.com/jhbsz/LC4/blob/6cdd53f2c112c47485fe4ad73feec91b789e09f5/package/beceemcscm/Makefile)。
- 弱证据：社区设备资料中的 Gemtek/BCS5200/RT3070L/WIXFBR-117 关系；需由 PCB、芯片丝印或原厂资料确认。
