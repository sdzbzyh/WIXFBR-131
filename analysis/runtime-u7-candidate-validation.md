# U7 串口 shell 候选镜像：用户提供的运行时检查

日期：2026-12-16。来源是用户在对话中明确说明“来自你构建的镜像”的串口终端输出。助手没有接触设备或编程器；以下为对用户记录的整理，不是助手独立复测。

## 结论与验证范围

这次运行已不只是离线文件检查：记录显示系统从 NP Linux 路径启动到 BusyBox ash 提示符，并能执行若干只读诊断命令。输出中的 BusyBox、Linux 内核版本/日期与 U7 构建相符；启动参数显示 `boot_select=0`，Linux 根设备为 `/dev/mtdblock0`（分区 `fs0`）。这与用户确认 U7 为主用、当前运行固件一致。**因此，用户报告的 U7 修改候选至少在这次运行中启动进入了 NP Linux shell。**

这只验证了用户所测的这一份候选和这一轮启动；没有 U9 候选测试、重启稳定性/故障恢复测试或刷写流程验证。串口输出不能证明完整系统所有功能都健康，也不能证明其它设备修订版兼容。用户未提供编程器写入芯片 ID、写入地址/范围或写后完整读回校验，因此不据此宣称全片写回安全。

## 从输出可读出的运行事实

- `cat /proc/cpuinfo` 报告 `system type: Beceem Symphony`、处理器 0、`MIPS 4KEc V7.0`；dmesg 给出 CPU revision `00019070 (MIPS 4KEc)`。
- BusyBox banner 为 `v1.14.3 (2013-06-07 10:30:51 CST)`，与 U7 `bin/busybox` 的嵌入 banner 完全匹配；U9 banner 为 2011-11-18。NP 提示符及 `init=/init_np` 与 NP 用户态相符。
- `/proc/cmdline` 含 `console=ttyS0`、`root=/dev/mtdblock0`、`rootfstype=squashfs`、`boot_select=0`、`init=/init_np`、`mem=49M@438M`，固件版本字段为 `01.01.10.999 (06/07/2013)`。
- 运行时 `/proc/mtd` 报告的逻辑分区表：

  | 设备 | 大小 | 名称 |
  |---|---:|---|
  | mtd0 | 0x00c00000 (12 MiB) | fs0 |
  | mtd1 | 0x00040000 (256 KiB) | uboot |
  | mtd2 | 0x00140000 (1280 KiB) | jffs2 |
  | mtd3 | 0x00180000 (1536 KiB) | reserved0 |
  | mtd4 | 0x00010000 (64 KiB) | dsd |
  | mtd5 | 0x00010000 (64 KiB) | dsd1 |
  | mtd6 | 0x00040000 (256 KiB) | env |
  | mtd7 | 0x00010000 (64 KiB) | cs |
  | mtd8 | 0x00c00000 (12 MiB) | fs1 |
  | mtd9 | 0x00400000 (4 MiB) | reserved1 |

- dmesg 报告 Beceem SNOR probe 的 Chip Select 0 与 Chip Select 1 均成功，并各自创建 `BeceemFlash.0`、`BeceemFlash.1` 的 MTD 分区；显示的 ID 字节文本为 `x1 x20 x18 x3 x1`，日志给 `sz: 256`。这里照录驱动输出，不独立解释该 ID 编码或把 Linux 名称映射成实际芯片料号。
- dmesg 的用户定义 RAM 范围是 `0x03100000 @ 0x1b600000`（与内核命令行 `49M@438M` 相符），内核启动摘要为 `49648k/50176k available`。这只是当次 NP Linux 可见/被命令行描述的内存范围，**不能**推断另一颗 SoC 的 RAM、两颗 RAM 的容量总和或物理映射。
- `lsmod` 显示 `rt3052_iNIC`、`nr_handler`、`led_gpio`、`veosm`、`bcm_gdma`、`bcmlan`、`watchdog`、`mirrorDrv` 等当次已加载模块。dmesg 显示 iNIC firmware upload/startup 完成；`ifconfig -a` 显示 `bcmlan`、`br0`、`ra0`、`bcmeth`、`veosm0` 等接口。该日志证明这些驱动/接口在当次运行中出现，不等于外网、Wi-Fi 空口、交换机所有端口或 NP/WP 全功能经过端到端验收。

## 解释边界与后续影响

1. 用户提供的 `cat /proc/mtd` 是当前运行内核的**活动逻辑分区映射**，比只读固件中的 `mtdparts` 字符串更强；`root=/dev/mtdblock0` 与 `boot_select=0` 也明确显示这次从 `fs0` 启动。它仍不能单独证明 U7/U9 programmer 文件各自对应哪颗芯片/完整物理地址范围，或一份 16 MiB 文件应如何写入。
2. 输出中的 `console=ttyS0`、BusyBox ash 提示符和可执行的 `cat`/`dmesg` 等命令，表明本次运行的 Linux 串口交互路径工作。若用户报告的镜像确为 U7 修改候选，这也验证了新增 `/etc/inittab` shell 行所在的这次启动路径。
3. 静态归档中原始 `/etc/inittab` 只有 sysinit 行，`inittab_shell` 才含 ttyS0 respawn。因用户已明确说这次来自修改候选，这次观察支持修改候选带来的交互 shell；但不能由此推断原始 U7 的 shell 入口。
4. 仍未知：写入操作使用的芯片 ID/地址/长度与是否逐字节读回；当前两个 MTD 对应的物理 flash 芯片封装/容量和板上连线；U9 备用路径是否能启动/如何切换；`uboot` 分区现存代码及可恢复性；底层 flash 分区空洞与各设备实例的准确映射。不要用本次 Linux 运行结果作为写 U-Boot、环境区、校准/DSD 或备用区的授权。
5. 先前制备的 U7/U9 候选仍应分别保留。U7 的本次用户实测不等同于 U9 验证，也不代表 assistant 执行过任何硬件写入；本次没有对 U9 做任何操作。
