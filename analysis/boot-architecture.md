# 启动与处理器协作架构（从固件脚本静态重建）

**边界：** 本文来自 U7/U9 的 rootfs、内核字符串和脚本静态阅读；未执行固件，也没有板级原理图、串口实机日志或 U-Boot 环境转储。`NP`/`WP` 是固件命名的两个 Linux 启动角色，不据此臆断 SoC 核数/封装或物理总线细节。

## 直接观察到的事实

- 有独立的 `/boot/uImageNP` 和 `/boot/uImageWP`，分别对应两套 2.6.29.4 内核（镜像内核版本、日期等见 `README.md`）。根文件系统有 `/init_np`、`/init_wp`；`/etc/inittab` 把系统初始化入口配置为 `/setup_np.msh`。
- `/setup_np.msh` 从 `/proc/cmdline` 解析 `init=/init_np` 或 `init=/init_wp` 以设置 `cpuid`，并通过 `fw_printenv` 读取 `factory`、`product`、`conshell`、`mid` 等 U-Boot 环境值。
- 两侧通过 Beceem 模块构造 `veosm0` 虚拟链路，固件脚本使用 `169.254.0.1`（WP）与 `169.254.0.2`（NP）；NP 侧加载 `bcm_gdma.ko`、`veosm_np.ko`，WP 侧加载 `veosm_wp.ko`。WP 启动 NFS 服务，NP 等待后通过该链路挂载 WP 导出的 `/var/log`、`/tmp/share`、`/mnt/jffs2`。模块元数据将 `veosm` 描述为 “BCS5350 virtual ethernet over shm driver”。这是两个软件执行域协作的强证据，但共享内存的地址、硬件拓扑和各自处理器型号仍待确认。
- NP 侧另加载 `drxvi314_np.ko`、`bcmlan.ko`、`watchdog.ko`；WP 侧加载 `drxvi314_wp.ko`。用户空间由 `msg_center`（NP）和 `wmx_mgr`（WP）分别启动。脚本显式跳过 WIXFBR-131 的 VOIP 模块加载。
- 硬件相关接口名为 `bcmeth`（WiMAX）、`bcmlan`（LAN）、`ra0`（Wi-Fi）、`veosm0`（NP/WP 私有互联）。配置将 Wi-Fi 设为 RT3052 iNIC，并在 rootfs 中包含 Ralink `RT3052_iNIC.ko` 和 iNIC 固件。`BCS5350` 与 Beceem 元数据/文件名有关；尚不能据此把具体处理器料号或主 SoC 系列定论。

## 启动顺序（从 `/setup_np.msh` 重建）

1. 各 initramfs 启动时挂载 proc、sysfs、tmpfs、devpts，创建 `/dev` 并由 `mdev` 填充设备节点；NP/WP 分支分别运行用户态初始化。内核命令行提供 `init` 角色。
2. WP 分支延迟 2 秒后，如果 `factory=1`，仅加载镜像驱动并退出初始化脚本；否则挂载 JFFS2 到 `/mnt/jffs2`，设置目录所有者，加载 `mirrorDrv`、WiMAX WP 模块、GPIO/LED 与 `veosm_wp`，启动 NFS 服务，等待 NP 的 CMS 就绪信号，再启动 `wmx_mgr`。
3. NP 分支启动 watchdog、镜像与 LAN 模块，加载 WiMAX NP 及 `bcm_gdma`/`veosm_np`，启用 `bcmeth`，初始化 LED；正常模式随后轮询挂载 WP 导出的 NFS 目录，启动消息中心 `msg_center`，再同步/重置启动计数。工厂模式有不同路径，并能配置工厂网络服务。
4. LED/GPIO 模块通过 `/dev/reset_gpio` 和 `led_gpio.ko` 初始化；启动参数包含工厂状态、硬件类别、master/reset-button 角色。设备环境变量中的型号 `mid` 决定 WIXFBR-131 专属逻辑。

脚本还有 watchdog、boot_select/boot_count 更新以及 U-Boot 环境读写逻辑。需要注意：工厂模式 `write_jffs2=1` 时会把 JFFS2 镜像写入 MTD；该脚本选择 `FLASHID=C22018C220` 时使用 MXIC 镜像，否则用 SPANISH 镜像。分析时未运行这些写 Flash 命令。

## 可确认/不可确认的 Flash 信息

- `mount_jffs2()` 会从 `/proc/cmdline` 提取 `mtdparts=`，按分区声明顺序遍历分区；找到名称含 `jffs2` 的分区后，WP 挂载对应 `/dev/mtdblockN` 到 `/mnt`，NP 挂载到 `/mnt/jffs2`。
- `mtd write ... jffs2` 也以分区名 `jffs2` 作为目标。内核字符串表明存在 flash/MTD/SPI flash 支持，但仅凭 rootfs 和提取的内核字符串无法可靠恢复实际 MTD 型号、分区偏移/长度、擦除块尺寸、启动槽布局或运行时 `mtdparts`。不要按固件文件偏移推导物理 Flash 分区；后续需拿到可验证的内核命令行/`/proc/mtd`、U-Boot 环境、板级资料或串口输出。

## 对主线 OpenWrt 移植的影响

这不是单一 Linux rootfs 直接换内核的普通路由器场景：至少有双镜像/双启动角色、NP/WP 间的私有共享内存虚拟以太网、NFS 协调、厂商 WiMAX 驱动和专用 LED/Flash/boot-count 接口。主线支持的最小可行目标应先明确哪一个 CPU/处理器域实际承载可启动的 OpenWrt，以及断开/替换 WiMAX WP 后 NP 是否仍可独立启动。若主线只替换其中一侧，必须保留另一个角色所需接口或提供兼容层；若目标是单一主线系统，则需证明硬件能够单侧运行并重建 MTD、网络、Wi-Fi、GPIO、看门狗和恢复流程。

建议下一阶段先对两份 raw kernel 做有针对性的 MIPS32R2 big-endian 反汇编，抽取内核配置（若存在 IKCONFIG）、启动参数与可恢复的设备/寄存器线索；并整理 `setup_np.msh`、设备配置及模块符号/重定位证据。分区布局和准确芯片识别在取得设备侧证据前保持“未知”。
