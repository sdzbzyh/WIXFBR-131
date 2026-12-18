# WIXFBR-131 OpenWrt 移植 — 阶段矩阵与路线

更新日期：2026-12-17。范围按用户指示为 **U7-only**（U9 暂停）。本文只陈述各阶段
的交付/验证状态；证据索引见 [`../../analysis/README.md`](../../analysis/README.md)，
工程与构建说明见 [`../README.md`](../README.md)。

> **⚠ 2026-12-17 实机测试反馈：首个 v2 交付镜像三页面均不可达（串口乱码）。
> 根因（切片管线丢失执行位等 4 项）已定位并修复为 v3；完整分析、诊断入口与
> 复测清单见 [`实机故障修复-2026-12-17.md`](./实机故障修复-2026-12-17.md)。
> v3 交付件已重新生成并通过 37 项测试（含 10 项新增运行时假定审计）。**

## 阶段矩阵

| 阶段 | 内容 | 状态 | 验证级别 |
|---|---|---|---|
| **0. 静态分析** | 固件解包、NP/WP 启动链、GDMA/SHM、VEoSHM、iNIC MII/RaCfg、bcmlan/AR8236、fwupgrade/adjust_power、内存/MTD 证据 | **完成** | 离线静态（`analysis/` 全套，含反汇编与可复现脚本） |
| **1. OpenWrt 用户态混合层** | OpenWrt base-files 风格布局 + ubus/ubusd/uci/jshn（静态 MIPS32R2 大端 musl）+ uci-defaults，叠加在已实机验证的 U7 厂商内核/模块/NP-WP 契约上；16 MiB 候选镜像 | **已交付候选** | 离线构建 + 16 项单元测试 + 构建期逐文件校验 + 可复现性（重建哈希一致）；**实机测试待用户执行** |
| **1b. 树内 OpenWrt target** | `target/wixfbr131`（v25.12.6 约定），树内产出同一工厂镜像的工程接口 | **代码就绪，未端到端执行** | 沙箱无法构建 OpenWrt 工具链（网络受限）；首次实机环境使用时预期需小修 |
| **2. 服务层扩展** | netifd/procd（或 busybox-init 服务集）、firewall、dnsmasq 迁移、LuCI、opkg feeds | **未开始** | 依赖 Stage 1 实机验证；注意 2.6.29.4 内核对现代服务的内核特性需求 |
| **3. 受控实机迭代** | 用户侧刷写候选 → 串口观察 → 逐项验证 ubus/uci/厂商栈共存 → 修复循环 | **待用户** | 本仓库不做硬件写入；按 `analysis/serial-access-plan.md` 的防写入条件操作 |
| **4. BCS5350 内核/平台移植** | 主线内核 + BCS5350 平台代码（CPU/时钟/中断/UART/MTD/GDMA/SHM/NP-WP）+ RT3050F iNIC + AR8236 + 射频校准保留 | **阻塞** | 需要下列解锁项；在此之前不要伪造 DTS/内核配置 |

## Stage 1 交付物

- `artifacts/openwrt-u7/U7-openwrt-stage1.bin`（16 MiB，SHA-256 见
  `artifacts/openwrt-u7/image-manifest.txt`）+ manifest。
- 构建流水线 `openwrt-port/build/`（fetch/host-tools/组件/组装，全部可复现；
  仅依赖 github.com/codeload 与 PyPI）。
- 覆盖层 `openwrt-port/overlay/`（9 个文件，含禁写 Flash 回归守护测试）。
- 测试 `openwrt-port/tests/`（16 项）。
- 树内 target `openwrt-port/target/wixfbr131`。

### 相对 U7 归档的全部变更（构建器逐文件校验）

- 新增：`/etc/openwrt.rc`、`/etc/banner`、`/etc/openwrt_release`、
  `/etc/openwrt_version`、`/etc/config/{system,network,wireless}`、
  `/etc/uci-defaults/10_wixfbr131`、`/etc/init.d/ubusd`、
  `/usr/sbin/ubusd`、`/usr/bin/{ubus,uci,jshn}`、`/usr/bin/uci-bin`。
- 修改：`/etc/inittab`（原行保留居首，追加 `/etc/openwrt.rc` sysinit 与
  ttyS0 串口 shell 行）。
- 其余厂商文件（含 `/boot/uImageNP|uImageWP|macxvi350.bin`、`/root/*.ko`、
  `/lib/modules/2.6.29.4`、uClibc、msg_center 等）**逐字节一致**。
- 镜像尾部：重建 SquashFS 之后到 EOF 与 `U7.bin` 逐字节一致；硬边界
  `0x00c00000`（= 运行时 `/proc/mtd` 的 `uboot` 分区起点）以内 SquashFS
  `bytes_used` 9,027,850（12 MiB 预算内）。

## Stage 1 实机检查单（用户侧，全部只读优先）

1. 刷写前：确认目标芯片/分区与恢复方案（见 `analysis/serial-access-plan.md`）；
   备份原件；写后读回核对。
2. 观察串口：应依次出现厂商 `System startup...`、`openwrt.rc: stage1 layer start`、
   `openwrt.rc: stage1 layer ready`，然后 `NP #` 提示符（BusyBox banner 应为
   `v1.14.3 (2013-06-07 ...)`）。
3. 只读验证：`cat /tmp/openwrt.log`；`ubus list`（应出现 `system`? —— Stage 1
   只有 ubusd 自身，`ubus list` 输出为空属正常，`ubus -t 1 list` 不报连接错误即
   总线工作）；`uci show system`；`uci set system.@system[0].timezone='UTC'`
   后 `uci commit system` 应写入 `/mnt/jffs2/openwrt/config/system` 并在重启后
   保留（uci 持久存储，见 `openwrt-port/README.md`）；`lsmod`/`ifconfig -a`
   应与 U7 基线一致（bcmlan、br0、ra0、bcmeth、veosm0 等）。
4. 回归验证：Wi-Fi/网络/Web UI 等厂商功能行为应与 U7 相同（本层不动它们）。
5. 不要运行的安全禁区：`fw_setenv`、`adjust_power`、`wifi_eeprom`、`setmac`、
   `wifi_default.sh`、`SaveExtE2P`、`fwupgrade`、`/dev/mtd*` 写入。

## Stage 4 解锁项（内核移植的前置条件）

1. **BCS5350 平台资料**：寄存器/内存映射、时钟复位、IRQ、UART、启动媒介与
   物理 Flash 映射（当前只有逻辑 MTD 表与二进制常量地址证据）。
2. **可构建的内核基线**：厂商 BSP/内核源码或等价第一手资料；NP/WP handoff stub
   （`load_address+0x259c`，`0xbfc024fc == 0x1d1ec0de` 分支）与双域语义的权威说明。
3. **GDMA/SHM/VEoSHM 协议**：描述符、ring/doorbell、cache 一致性、IRQ 模型的
   可实现规格（`analysis/beceem-platform-analysis.md`、`veoshm-analysis.md` 已列
   出二进制级接口清单）。
4. **RT3050F iNIC 传输层**：MII/RaCfg 固件上传协议规格或可许可源码
   （`analysis/inic-driver-analysis.md` 边界）。
5. **恢复链**：验证过的 U-Boot 救援/整片备份-回写方案（`ubootkit-compatibility.md`
   结论：现有 uBootKit 分支不可直接用于本设备）。
6. **许可**：闭源模块（`led_gpio.ko`、`si3217x.ko` 标注 All rights reserved；
   `bcmlan.ko`/`rt3052_iNIC.ko` 无 license 字段）的再发布/移植授权。

在以上解锁前，`target/wixfbr131` 的 `KERNEL_PATCHVER` 仅为占位，任何由其构建的
内核都不具备启动能力，禁止刷写。

## 已知限制与风险

- **混合 libc**：OpenWrt 组件是静态 musl（在 2.6.29.4 上运行属低风险但未实测；
  musl 官方下限 2.6.39，涉及的系统调用差异已评估为边缘场景）。厂商栈完全不依赖
  新组件，新组件失败不影响厂商启动路径（`/etc/openwrt.rc` 之后才运行、且幂等）。
- **无 netifd/procd**：Stage 1 不接管网络/服务管理；`/etc/config/*` 为顾问性。
- **串口 shell 无认证**：与已验证候选一致，受控环境使用。
- **uci 持久化存储写入 jffs2**：`/mnt/jffs2/openwrt/` 是本层唯一持久化写区
  （不触碰厂商 `conf/`/校准/环境变量；可整目录删除回退）；`/mnt/jffs2` 不可用时
  uci 回落只读 `/etc/config`（读可用、commit 失败但无害）。
- **树内构建未跑通**：`target/` 是接口与占位，不是已验证产物源。
- **写入类功能全部默认关闭**（`ubootkit.main.{write,env_write,webterm_shell}=0`），
  需 LuCI「设备信息」页显式开启；Bootloader/MAC/全环境复位等锁定项保留入口并说明原因。
- **实机验证未进行**：LuCI 登录/三 Web 入口/厂商功能（WiMAX/WiFi/LED/WPS/telnetd/
  udhcpd）/uBootKit 各页/固件升级闭环均待用户刷写后验收。
- **U9 不在范围**；本阶段不比较、不修改 U9。

## 交付物（阶段 2/3 终态）

| 文件 | 说明 |
|---|---|
| `artifacts/openwrt-u7/U7-openwrt.bin` | 16 MiB 编程器全片镜像（CI 构建，`build_tag=ci-*`） |
| `artifacts/openwrt-u7/U7-openwrt-rootfs.bin` | 运行时 Web 升级用纯 SquashFS（≤12 MiB） |
| `artifacts/openwrt-u7/image-manifest.txt` | 清单（SHA-256、SquashFS 参数、保留区校验、组件针脚） |
| `openwrt-port/ci-out/rootfs-slice.tar.gz` | LuCI 栈切片（248 文件，含 zh-cn 翻译） |
| `openwrt-port/ci-out/ci-build-log.txt` | CI 构建日志摘要 |

复查结论（2026-12-17，多轮自主复查）：镜像 16 MiB/哈希一致/保留区逐字节未动/
空闲区 0xFF/升级镜像=主镜像前缀；切片落位正确（owrt-libs 族迁移、cgi 齐备、
厂商文件完整）；全部 CGI 与服务脚本 dash 语法通过；27 项离线测试全绿。

- 2026-12-18 v7.2：/upload 多分区写（uboot/fs0/jffs2/env，PIN+校验+回读验证）——
  用户确认解除"仅写 uboot 分区"；框架上传窗 0xBE600000 12MiB；tests 52/52。

- 2026-12-18 v7.3：实机 v7.2 themes/null 复现定谳=cp -n 在 BusyBox 1.14.3 不受支持→
  空 store bind 盖种子（构建侧经归档清单自证清白）；openwrt.rc 三重防线修复；
  U-Boot 入口=bootdelay 0 无窗口→走 fw_setenv（/dev/mtd6 标准 crc32 环境）设 bootdelay=3。
