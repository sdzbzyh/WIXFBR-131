# uBootKit 对 WIXFBR-131 的分支审查与适配判断

审查日期：2026-12-16。范围为用户给出的 `sdzbzyh/uboot-qsdk12.5-build` 全部可见分支头（`git ls-remote --heads`，共 9 个），以及本仓库 U7/U9 programmer-read 文件和已记录板级证据。仅作源码/文件静态审查；未运行 U-Boot、未接触设备/编程器、未执行任何写操作。

## 结论

**可把 uBootKit 的部分通用维护功能作为移植参考，但不能把该仓库任一现成 U-Boot 二进制、目标配置或整套板级实现直接用于 WIXFBR-131。当前没有可供本设备直接构建或安全刷写的 uBootKit target。**

原因不是简单的“同为 MIPS 就能移植”：WIXFBR-131 的主 SoC 按用户确认是 BCS5350，内核/启动日志指向大端 MIPS 4KEc、MIPS32 R2；RT3050F 是带独立 RAM、无 Flash 的附属 iNIC/Wi-Fi 芯片。目标启动固件是老的 Beceem 定制 U-Boot 1.3.4。被审仓库主线构建流程主要针对 Qualcomm IPQ ARM 板；PA-220 分支则针对 OCTEON MIPS64，并在不同的 U-Boot 2013.07 源码和启动阶段上构建。三者的 CPU ABI、SoC 初始化、板级代码、内存和镜像/启动链均不同。

**适配可能性：** 若取得与 BCS5350 板级启动链相符的 U-Boot 源码/足够的板级规格，可以在相应 U-Boot 基线上重新移植经筛选的上层功能（例如只读信息页、有限的串口/网络维护界面）。这不等于已有 BCS5350 U-Boot 源码、已证明可构建或已证明可启动。写 Flash、改环境、固件上传等高风险模块不能先照搬。

## 九个分支头逐项盘点

仓库分支名和下列提交以本次审查时 `git ls-remote`/克隆到的头为准。分支之间有大量共同历史和 PA-220 工作迁移，不能把每个分支都理解为一套不同硬件支持。

| 分支 | 审查头 | 分支内容/意义 | 对 BCS5350 的直接支持 |
|---|---|---|---|
| [`main`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/main) | `cdba01af` | README 与 `build.sh` 的产品化入口列出 IPQ50xx/53xx/60xx/807x 设备；脚本导出 `ARCH=arm`、`CROSS_COMPILE=arm-openwrt-linux-`。脚本里还留有 ipq95xx 平台配置项，但没有相应设备项。 | 未发现 |
| [`fix/fg2000-aw9523-led`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/fix/fg2000-aw9523-led) | `fa37eb6a` | FG2000 的 AW9523 LED 修复支线；仍属 IPQ807x/ARM 板级工作。 | 未发现 |
| [`feature/pa220-independent-build`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/feature/pa220-independent-build) | `985598df` | 该分支头与多条支线共享的前 PA-220 基线；头提交实际是 FG2000 设备树更新，此头尚无独立 PA-220 build entrypoint。 | 未发现 |
| [`feature/pa220-octeon`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/feature/pa220-octeon) | `9829763d` | 加入单独的 PA-220 OCTEON build entrypoint；没有把其塞进原 Qualcomm IPQ build path。 | 未发现 |
| [`feature/pa220-maintenance`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/feature/pa220-maintenance) | `509438df` | 在独立 PA-220 基线添加维护命令/patch overlay。 | 未发现 |
| [`feature/pa220-ubootkit-web`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/feature/pa220-ubootkit-web) | `473a1a9c` | 最完整的 PA-220 uBootKit/Web 适配研究与实施分支，包含 PA-220 独立 U-Boot 构建、网络/Web 功能 patch 和审计文档。 | 未发现 |
| [`arena/c9552be4-uboot-qsdk12-5-build`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/arena/c9552be4-uboot-qsdk12-5-build) | `45c07fbd` | 以 PA-220 工作为主的后续分支；提交记录含构建产物发布和未验证的 rescue 工作区记录。 | 未发现 |
| [`arena/fceca22a-uboot-qsdk12-5-build`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/arena/fceca22a-uboot-qsdk12-5-build) | `82f65e49` | 后续 PA-220/K8 功能与项目接续文档；继承独立 OCTEON 方向。文档里包含历史状态，不能把陈旧说明当作当前设备事实。 | 未发现 |
| [`arena/8dd2788f-uboot-qsdk12-5-build`](https://github.com/sdzbzyh/uboot-qsdk12.5-build/tree/arena/8dd2788f-uboot-qsdk12-5-build) | `8ebb9a35` | 本次读取到的最新头；含 PA-220 项目迁移/后续产物和历史记录，仍没有 WIXFBR-131/BCS5350 target。 | 未发现 |

对上述 9 个分支执行了针对 `BCS5350`、`RT3050`、`WIXFBR` 的文本检索，均没有命中。这个结果只说明未发现设备专用标识/板级 target；不能代替对任意通用代码可复用性的评估。

## 两条 U-Boot 代码路径都不等于本设备

### Qualcomm IPQ 主线

根 README 把产品定位为 Qualcomm IPQ U-Boot。公开设备配置集中于 IPQ50xx、IPQ53xx、IPQ60xx、IPQ807x；`build.sh` 实际导出 ARM 架构及 `arm-openwrt-linux-` 交叉编译器。源码树里虽有 QCA MIPS32 子目录，那是 Qualcomm Atheros SoC 的板级实现；目录存在不意味着 BCS5350 被支持。它不能因“架构里有 MIPS32”而视作可直接套用。

### PA-220 uBootKit/Web 支线

`doc/PA220.md` 明确说明 PA-220 走独立的 `sdzbzyh/pa220-openwrt` U-Boot 源树及 `octeon_pa220_config`，使用 OCTEON SDK MIPS64 工具链；其 U-Boot 是 2013.07 的 PA-220 板级移植，设计为原厂 stage 1/1.5/2 之后的 stage 3，由前级初始化 DRAM。它不是 IPQ build 的一个小配置，也不是通用 MIPS U-Boot 镜像。

这一支的可借鉴之处是**移植方法**：锁定真正目标的 U-Boot 源码/版本，单独建立 build entrypoint，把 uBootKit 上层组件与目标 SoC/存储/网卡钩子隔离；PA-220 的 OCTEON 驱动、memory map、镜像头、分区代码则不能搬到 BCS5350。

## 与本机文件及 U7 候选运行记录的交叉检查

- U7/U9 文件开头均为 SquashFS `hsqs`，因此这两份文件不是可直接确认的 U-Boot 输入源码或标准 U-Boot 更新包；其编程器完整读出范围/芯片身份仍未记录。
- 但在原始 `U7.bin` 的**文件偏移** `0x00c00000` 到 `0x00c3ffff`（256 KiB）可找到 U-Boot 代码/字符串，版本字符串位于 `0x00c2a068`：`U-Boot 1.3.4-svn1656 (Nov  3 2011 - 22:58:38)`。此 256 KiB 区域 SHA-256：`a25b4d4486129682fd26ba7184fbd53f3d69aaa374501f8570daa6fab3cd1398`。
- U7 中还出现 `mtdparts=BeceemFlash.0:...256k@12582912(uboot)...;BeceemFlash.1:...4096k@12582912(reserved1)` 字符串，以及含 `sf erase`/`sf write` 的 `tftp_uboot` 环境文本。它们是固件内静态字符串，不能当成已执行命令或经实机确认的分区映射。
- U9 在同一文件偏移 `0x00c00000–0x00c3ffff` 的 256 KiB 全为 `0xff`，SHA-256：`3b874d3ba46c638fc3094f8e92fb744ca974893873f8885f54e23760f9b6311b`。用户已确认 U7 是主用且当前运行的固件、U9 是备用固件；此处确认的是逻辑固件角色。该文件区差异本身不能证明物理 Flash 编号、芯片槽位或写入映射。
- 用户后来报告 U7 串口 shell 候选的实机输出来自助手构建的镜像。该次 `console=ttyS0`、`boot_select=0`、`root=/dev/mtdblock0`、`init=/init_np`，并进入 `NP #` ash；Linux `/proc/mtd` 显示 `mtd0=fs0`、`mtd1=uboot` 等当前逻辑表，dmesg 枚举 Chip Select 0/1 两个 BeceemFlash MTD 实例。用户运行的 iNIC/Beceem 模块也能在该次 Linux 启动中加载/出现。精简证据记录见 [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md)。这是 U7 用户态候选的实机启动证据，不是 U-BootKit 启动/功能验证。
- 以上仅定位了旧 U-Boot 版本和映像中的相关区域，并取得一次 Linux 运行时逻辑 MTD 表；没有恢复完整可重建 U-Boot 源代码、配置、板级寄存器表、DDR 初始化代码或物理 Flash 写入映射。U7/U9 文件边界不等同于物理芯片/分区边界。

因此本设备眼下最重要的适配基线是 Beceem 定制 U-Boot 1.3.4（如果后续确认其源码/启动链），而不是仓库的 IPQ build，也不是 PA-220 OCTEON binary。MIPS 4KEc 与 OCTEON MIPS64 不能混为一个 ABI；MIPS 指令集家族相近不意味着启动代码、内存布局或二进制兼容。

## 建议的适配边界与阶段

若项目继续，先只做不写存储的底层研究与目标支持框架，不构建可刷文件：

1. **固定启动链证据**：把 U7 的候选 U-Boot 256 KiB 文件区与可用串口版本/boot log、环境文本和内核启动信息交叉校验；查明 U7/U9 的编程器芯片 ID、读起始地址/容量/覆盖范围。不得仅按 `0xc00000` 推断物理写入地址。
2. **寻找/重建 BCS5350 U-Boot build inputs**：优先厂商 BSP/板级源码、准确工具链、defconfig、链接地址、交叉构建与镜像头格式。若只有二进制，先做静态架构/入口/字符串分析，不能把反汇编等同于可维护源码。
3. **最小串口目标**：先确认原 bootloader 本身是否可复现、控制台和 autoboot 中断行为；不改环境、不重启到写入分支、不写 Flash。仅能在明确允许的 RAM 试运行与恢复条件下考虑进一步运行验证。
4. **板级只读底座**：实现/核对 BCS5350 的 CPU、时钟、RAM 报告、SPI/Flash 探测和只读分区信息；对 MTD、双芯片及环境区不做猜测。RT3050F 是附属 iNIC，不把它当成主 target 或 Flash 控制器。
5. **上层功能分级**：先评估只读串口信息与静态页面。U7 Linux 实机输出确认该次运行中 `bcmlan`、bridge、iNIC/`ra0` 等接口出现并加载，但这不证明 U-Boot 阶段已有 BCS5350 Ethernet 驱动或链路端到端可用；网络 Web 服务仍需独立验证 U-Boot 的 `bcmlan`/AR8236 支持，不可假设 Linux `rt3052_iNIC` 模块能直接用于 U-Boot。最后才考虑上传/备份/恢复；实际 erase/write handler 默认排除，除非分区、完整备份和独立恢复路径均已验证并另行授权。

## 安全边界

- 本报告没有在设备上执行任何操作。提及的 U-Boot 环境文本中有擦除/写入字符串，**没有运行，也不应为测试而运行**。
- 用户确认 U7/U9 的逻辑角色分别为主用（当前运行）与备用；但不能因此断定每份是整片 Flash、对应的物理芯片/分区，或可整片回写的镜像。
- 用户报告 U7 串口 shell 候选已进入 Linux NP ash；该 shell 属于 Linux 用户态，与 U-Boot uBootKit 是两层不同启动阶段。它不等于已获取 U-Boot 命令行、U-Boot 源码或安全刷机通道；U9 候选没有相应实机验证。
- 适配结论：**上层部分功能有条件可移植；当前无目标 U-Boot 源码/构建目标与启动映射，不能交付 WIXFBR-131 可刷 U-Boot，也不建议把任一分支的预编译 BIN 写入设备。**
