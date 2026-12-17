# 启动与处理器协作架构（从固件脚本静态重建）

**边界：** 本文来自 U7/U9 的 rootfs、内核字符串和脚本静态阅读，并结合用户提供的板级信息：BCS5350 为主 SoC，RT3050F 为附属芯片；PCB 观察显示两颗 SoC 各自有 RAM，RT3050F 无 Flash；另有 AR8236-AL1A 交换芯片和用户确认型号 MGFS39E2527A-01 RF 功率放大器。用户说明设备串口输出极其有限，已提供目前全部可用内容；没有原理图、芯片近照或 U-Boot 环境转储。未执行固件。`NP`/`WP` 是固件命名的两个 Linux 启动角色，不据此臆断 SoC 核数/封装或物理总线细节。芯片识别与置信度见 [`board-hardware.md`](board-hardware.md)。

## 直接观察到的事实

- 有独立的 `/boot/uImageNP` 和 `/boot/uImageWP`，分别对应两套 2.6.29.4 内核（镜像内核版本、日期等见 `README.md`）。根文件系统有 `/init_np`、`/init_wp`；`/etc/inittab` 把系统初始化入口配置为 `/setup_np.msh`。按用户补充，仓库内 U7 与 U9 是从设备用编程器读出的两份镜像；每份都同时含 NP/WP 两套内核。**用户确认 U7 是主用且当前运行的固件，U9 是备用固件**；这是用户提供的设备状态，尚未由我们独立读取启动变量核验。软件 build banner 分别标为 U7 2013、U9 2011。编程器读出的芯片 ID、地址范围、是否整片覆盖，以及逻辑主/备用固件如何映射到物理 Flash/分区仍未知。
- 用户报告 U7 候选已实际启动，并提供串口 NP shell 输出：当次 `console=ttyS0`、`boot_select=0`、`root=/dev/mtdblock0`、`init=/init_np`；`/proc/mtd` 将 mtd0 标为 `fs0`，dmesg 枚举 BeceemFlash.0/1。该次运行表明当前 Linux 从 fs0 启动，且串口 ash 可交互；它不确定 U9 是否可启动、写入映射或恢复安全。完整摘要见 [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md)。
- `/setup_np.msh` 从 `/proc/cmdline` 解析 `init=/init_np` 或 `init=/init_wp` 以设置 `cpuid`，并通过 `fw_printenv` 读取 `factory`、`product`、`conshell`、`mid` 等 U-Boot 环境值。
- 从提取出的 NP/WP raw kernel 检查标准 Linux `IKCFG_ST`/`IKCFG_ED` 标记，均未发现；这不等同于恢复了 `.config`，也不排除 BSP 外部文件或厂商私有格式。探测脚本与版本哈希见 [`kernel-config-probe.txt`](kernel-config-probe.txt)。raw kernel 的入口反汇编发现 NP/WP 都先检查 `0xbfc024fc == 0x1d1ec0de`；若相等，则跳转到 `0xbfc024f8` 中的地址，否则继续正常启动。对应入口/stub 在 U7/U9 两版逐字节相同。它是可验证的厂商 handoff 分支，但生产者、用途和物理映射尚未确定；清单见 [`kernel-entry-disassembly.txt`](kernel-entry-disassembly.txt)。
- 两侧通过 Beceem 模块构造 `veosm0` 虚拟链路，固件脚本使用 `169.254.0.1`（WP）与 `169.254.0.2`（NP）；NP 侧加载 `bcm_gdma.ko`、`veosm_np.ko`，WP 侧加载 `veosm_wp.ko`。WP 启动 NFS 服务，NP 等待后通过该链路挂载 WP 导出的 `/var/log`、`/tmp/share`、`/mnt/jffs2`。模块元数据将 `veosm` 描述为 “BCS5350 virtual ethernet over shm driver”。这是两个软件执行域协作的强证据；它们在物理上的实现（核、协处理器、双镜像系统或其它）仍待硬件资料/实机日志确认。
- NP 侧另加载 `drxvi314_np.ko`、`bcmlan.ko`、`watchdog.ko`；WP 侧加载 `drxvi314_wp.ko`。用户空间由 `msg_center`（NP）和 `wmx_mgr`（WP）分别启动。脚本显式跳过 WIXFBR-131 的 VOIP 模块加载。
- 硬件相关接口名为 `bcmeth`（WiMAX）、`bcmlan`（LAN）、`ra0`（Wi-Fi）、`veosm0`（NP/WP 私有互联）。用户报告板上有 `BCS5350-2` 和 `RT3050F`；固件有 Ralink `RT3052_iNIC.ko`、iNIC 固件，并包含其构建路径 `/home/daniel_juang/BCS5350/.../ralink_iNIC/module-v2.4.0.0/`。这些固件线索与用户确认的板级角色一致：BCS5350 是运行 NP/WP 固件的主平台，RT3050F 是 iNIC/Wi-Fi 附属子系统；这不确认芯片间所有物理总线/管脚连接，不能把 RT3050F 直接当作整机主 CPU。证据矩阵及主线 target 风险见 [`board-hardware.md`](board-hardware.md)。

## 启动顺序（从 `/setup_np.msh` 重建）

1. 各 initramfs 启动时挂载 proc、sysfs、tmpfs、devpts，创建 `/dev` 并由 `mdev` 填充设备节点；NP/WP 分支分别运行用户态初始化。内核命令行提供 `init` 角色。
2. WP 分支延迟 2 秒后，如果 `factory=1`，仅加载镜像驱动并退出初始化脚本；否则挂载 JFFS2 到 `/mnt/jffs2`，设置目录所有者，加载 `mirrorDrv`、WiMAX WP 模块、GPIO/LED 与 `veosm_wp`，启动 NFS 服务，等待 NP 的 CMS 就绪信号，再启动 `wmx_mgr`。
3. NP 分支启动 watchdog、镜像与 LAN 模块，加载 WiMAX NP 及 `bcm_gdma`/`veosm_np`，启用 `bcmeth`，初始化 LED；正常模式随后轮询挂载 WP 导出的 NFS 目录，启动消息中心 `msg_center`，再同步/重置启动计数。工厂模式有不同路径，并能配置工厂网络服务。
4. LED/GPIO 模块通过 `/dev/reset_gpio` 和 `led_gpio.ko` 初始化；启动参数包含工厂状态、硬件类别、master/reset-button 角色。设备环境变量中的型号 `mid` 决定 WIXFBR-131 专属逻辑。

脚本还有 watchdog、boot_select/boot_count 更新以及 U-Boot 环境读写逻辑。需要注意：工厂模式 `write_jffs2=1` 时会把 JFFS2 镜像写入 MTD；该脚本选择 `FLASHID=C22018C220` 时使用 MXIC 镜像，否则用 SPANISH 镜像。分析时未运行这些写 Flash 命令。

## 可确认/不可确认的 Flash 信息

- `mount_jffs2()` 会从 `/proc/cmdline` 提取 `mtdparts=`，按分区声明顺序遍历分区；找到名称含 `jffs2` 的分区后，WP 挂载对应 `/dev/mtdblockN` 到 `/mnt`，NP 挂载到 `/mnt/jffs2`。
- 用户现已提供来自 U7 候选的一次运行时 `/proc/cmdline`、`/proc/mtd` 与 dmesg：当次 `boot_select=0`、`root=/dev/mtdblock0`、`console=ttyS0`、`init=/init_np`；mtdblock0 对应 `fs0`。内核报告 BeceemFlash.0/Chip Select 0 与 BeceemFlash.1/Chip Select 1 两个 MTD 实例，并列出 `fs0`/`uboot`/`jffs2`/`reserved0`/`dsd`/`dsd1`/`env`/`cs` 和 `fs1`/`reserved1` 的当前逻辑映射（详见 [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md)）。因此当前运行的 Linux 逻辑分区表和 U7 正从 fs0 启动已有直接运行证据；这不等于确认 programmer 文件读写范围、物理芯片型号/地址映射、U9 的切换/恢复路径或可安全整片回写。不要按编程器文件偏移替代设备上的 MTD 边界。
- `mtd write ... jffs2` 仍以分区名 `jffs2` 作为目标。`adjust_power` 静态引用 `/dev/mtd5`；该次 U7 运行的 `/proc/mtd` 将 mtd5 标为 `dsd1`，但这只建立了当前 Linux 逻辑编号对应关系，不证明 Beceem raw Flash/API 的所有 section，也不证明 U9 或其他设备版本相同。

## 对主线 OpenWrt 移植的影响

这不是单一 Linux rootfs 直接换内核的普通路由器场景：至少有双镜像/双启动角色、NP/WP 间的私有共享内存虚拟以太网、NFS 协调、厂商 WiMAX 驱动和专用 LED/Flash/boot-count 接口。主线支持的最小可行目标应先明确哪一个 CPU/处理器域实际承载可启动的 OpenWrt，以及断开/替换 WiMAX WP 后 NP 是否仍可独立启动。若主线只替换其中一侧，必须保留另一个角色所需接口或提供兼容层；若目标是单一主线系统，则需证明硬件能够单侧运行并重建 MTD、网络、Wi-Fi、GPIO、看门狗和恢复流程。

用户提供的板级信息确认 `BCS5350-2` 为主 SoC、`RT3050F` 为附属芯片；`AR8236-AL1A` 为以太网交换芯片，`MGFS39E2527A-01` 是 2.5–2.7 GHz RF 功率放大器。已生成的 MIPS32R2 入口反汇编、[`flash-update-analysis.md`](flash-update-analysis.md)、[`inic-driver-analysis.md`](inic-driver-analysis.md)、[`beceem-platform-analysis.md`](beceem-platform-analysis.md) 与 [`veoshm-analysis.md`](veoshm-analysis.md) 提供了启动、升级、iNIC 私有协议、GDMA/共享内存及 NP/WP 虚拟以太网数据路径的静态证据；用户新提供的 U7 候选运行日志进一步确认了当次 Linux 可见的 MTD 分区表和接口/模块状态。RT3052 iNIC 的 MII master lookup、VLAN/in-band 转发和 RaCfg 固件/profile 上传链路已有函数级证据；GDMA 固定地址、descriptor/FIFO 操作、IRQ/tasklet 和 cache/shm 依赖，以及 VEoSHM NP/WP 描述符复制、回调及启动顺序也已追踪。当前运行实例的逻辑 MTD 表已有实机输出；programmer 文件与物理 Flash 的映射、两颗 RAM 型号/容量、BCS5350 侧 Flash 的器件身份，以及 GPIO/MDIO/RF 偏置接线仍未知，除非由固件中新的直接证据或已有板级资料确认。
