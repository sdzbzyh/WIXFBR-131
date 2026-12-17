# WIXFBR-131 的 OpenWrt 移植（Stage 1）

本目录是 **CLEAR Hub Express（Gemtek WIXFBR-131，Beceem BCS5350 主 SoC）** 的
OpenWrt 移植工程。它把 **OpenWrt 用户态**（base-files 风格布局、`ubus`/`ubusd`、
`uci`、`jshn`、uci-defaults、`/etc/config/*`）叠加到 **已实机验证可启动的 U7 厂商内核
与 NP/WP 厂商栈** 之上，产出 16 MiB 编程器格式候选镜像
`artifacts/openwrt-u7/U7-openwrt-stage1.bin`。

**当前状态：Stage 1 候选镜像已离线构建并通过全部校验；未做任何硬件写入/启动测试。**
阶段划分、阻塞项与后续路线见 [`docs/port-status.md`](docs/port-status.md)。
设备识别、启动链、GDMA/共享内存、iNIC、Flash 更新器等全部证据在
[`../analysis/`](../analysis/README.md)（本移植的输入）。

## 设计原则

1. **不破坏已验证的启动契约。** U-Boot → `uImageNP` → `/init_np` → BusyBox init →
   `/etc/inittab` → `/setup_np.msh`（NP/WP 模块、msg_center、Wi-Fi、WiMAX、LED、
   NFS 协同）逐字节保持与 U7 归档一致；唯一的厂商文件修改是 `/etc/inittab`
   （精确匹配守护，内容见下）。
2. **双 libc 并存，互不干扰。** 厂商二进制继续使用 uClibc 0.9.30
   （`/lib/ld-uClibc.so.0` 等原样保留）；新增的 OpenWrt 组件为
   **静态链接 musl**（MIPS32R2、大端、o32、soft-float），不占用 `/lib` 命名空间。
3. **纯增量。** 相对 U7 归档只新增 14 个文件（10 个覆盖层文件 + 4 个二进制）
   并修改 1 个文件（`/etc/inittab`）；其余厂商文件逐字节一致（构建器逐文件校验）。
4. **镜像级安全。** 组装器离线运行，不接触编程器/设备；保留区域从
   `0x00c00000`（`uboot` 分区起点，运行时 `/proc/mtd` 证据）到文件结尾与
   `U7.bin` 逐字节相同；覆盖层脚本经测试守护，禁止引用任何 Flash/环境/校准
   写入工具。

## 镜像里的 OpenWrt 层

| 路径 | 说明 |
|---|---|
| `/etc/inittab` | 厂商 sysinit 行在前；新增 `::sysinit:/etc/openwrt.rc`；再加 `ttyS0::respawn:-/bin/ash` 串口 shell（与已实机验证的 serial-shell 候选一致） |
| `/etc/openwrt.rc` | 层启动器（busybox init sysinit）：启动 `ubusd`、执行一次 `/etc/uci-defaults/*`、写 `/tmp/openwrt.log`；幂等、不阻塞、**绝不写 Flash/环境/校准** |
| `/etc/banner`、`/etc/openwrt_release`、`/etc/openwrt_version` | OpenWrt 身份标识 |
| `/etc/config/{system,network,wireless}` | uci 配置（network/wireless 为**顾问性**接口模型：bcmlan/br0/ra0/bcmeth/veosm0；Stage 1 不运行 netifd，接口仍由厂商脚本管理） |
| `/etc/uci-defaults/10_wixfbr131` | 一次性初始化（设置 hostname），成功后自删（只读根文件系统上删除失败时保留并按幂等方式重试） |
| `/etc/init.d/ubusd` | 服务脚本（busybox-init 兼容，可手动调用） |
| `/usr/bin/uci` | uci 前端 wrapper：优先使用 `/mnt/jffs2/openwrt/config` 持久存储（jffs2，重启保留；由 `/etc/openwrt.rc` 播种），否则回落只读 `/etc/config` |
| `/usr/sbin/ubusd`、`/usr/bin/ubus`、`/usr/bin/uci-bin`、`/usr/bin/jshn` | OpenWrt 系统总线与配置工具，静态 MIPS32R2 大端 musl（zig cc 构建，逐二进制 ELF 校验） |

`/etc/inittab` 的完整新内容（构建器以精确匹配守护此修改）：

```
::sysinit:/setup_np.msh
::sysinit:/etc/openwrt.rc
ttyS0::respawn:-/bin/ash
```

注意：`ttyS0` 行会启动**无认证的 root 串口 shell**（与 serial-shell 候选相同、
已被用户实机验证进入 `NP #`）。仅限受控实验环境使用。

## 构建

一键（拉源码 → 主机工具 → 交叉组件 → 组装镜像 → 测试）：

```sh
pip install --user --break-system-packages ziglang cmake ninja   # zig + cmake
openwrt-port/build/run_all.sh                                    # 默认构建树 ~/wixfbr-build
sudo python3 -m unittest discover -s openwrt-port/tests -v       # 或由 run_all 自动执行
```

分步脚本（均以 `WIXFBR_BUILD_DIR`（默认 `~/wixfbr-build`）为构建树，全部在仓库外）：

| 脚本 | 作用 |
|---|---|
| `build/fetch_sources.sh` | 从 codeload.github.com 拉取固定版本源码并校验 SHA-256（squashfs-tools 4.7.5、xz 5.4.1、json-c、libubox、ubus、uci） |
| `build/build_host_tools.sh` | 构建 host 端 xz/liblzma 与 **squashfs-tools 4.7.5（`LZMA_XZ_SUPPORT=1`，旧版 LZMA = SquashFS 压缩 id 2，厂商内核可挂载）**，并安装 `pkg-config` shim |
| `build/build_components.sh` | zig cc 交叉构建 json-c → libubox → ubus → uci（静态 musl，`-mcpu=mips32r2+soft_float`，链接期 strip），并做 ELF32 大端 MIPS o32 r2 校验 |
| `build/assemble_image.py` | **根运行**：合并 U7 rootfs 归档 + 覆盖层 + 二进制 → 守护式 inittab 补丁 → 重建 SquashFS（4:0/LZMA/128KiB/无 fragment）→ 校验逐文件一致性 → 拼装 16 MiB 镜像 → 写 manifest |
| `build/run_all.sh` | 以上全部 + 单元测试 |

构建产物是**可复现**的：相同输入两次构建的镜像 SHA-256 完全一致（已验证）。
网络仅需 `github.com` / `codeload.github.com`（本沙箱即如此约束下完成）。

## 测试

```sh
python3 -m unittest discover -s openwrt-port/tests -v
```

16 项纯 Python 离线测试（无需 root）：SquashFS 超级块字段、`bytes_used` 边界、
`0x00c00000` 保留尾与 `U7.bin` 逐字节一致、manifest 哈希/边界/inittab 哈希/二进制
ABI 记录一致性、覆盖层必备文件、**覆盖层脚本禁写 Flash 回归守护**、shebang 检查。
构建器自身还执行更严格的内容级校验（重建树 = U7 归档 + 覆盖层 + 二进制，
厂商文件仅 `/etc/inittab` 变化；新增文件元数据确定性；二进制无 PT_INTERP 等）。

## OpenWrt 源码树覆盖层（`target/`）

`target/wixfbr131/` 为 OpenWrt **v25.12.6** 树的自定义 target（board `wixfbr131`），
保留目标名给未来的 BCS5350 内核移植；`target/README.md` 说明如何放入树内并用
`mksquashfs4`（OpenWrt 自带、已启用 `LZMA_XZ_SUPPORT=1`）产出同一工厂镜像。
**注意：树内完整构建尚未在本沙箱执行**（沙箱无法构建 OpenWrt 工具链），
该路径是按 v25.12.6 约定编写、待实机环境验证的工程接口；离线路径
（`build/`）是产出 `artifacts/` 的已验证真源。Stage 1 镜像不使用
OpenWrt 树构建的内核——`KERNEL_PATCHVER` 只是占位，**切勿刷写**。

## 安全边界（务必阅读）

- 本仓库不连接编程器、不写设备。`artifacts/openwrt-u7/U7-openwrt-stage1.bin`
  是**候选镜像**：在确认物理 Flash 映射、完整备份与恢复路径之前不要写入设备
  （详见 [`../analysis/serial-access-plan.md`](../analysis/serial-access-plan.md) 与
  [`docs/port-status.md`](docs/port-status.md)）。
- 与 serial-shell 候选相同：镜像自带无认证 root 串口 shell；只在物理受控环境使用。
- 启动/调试期间**不要**运行：`fw_setenv`、`adjust_power`、`wifi_eeprom`、
  `setmac`、`wifi_default.sh`、`SaveExtE2P`、`fwupgrade` 及任何未经审查的
  `/dev/mtd*` 写路径（`../analysis/` 各文档记录了依据）。
- OpenWrt 层的唯一持久化写入是 **`/mnt/jffs2/openwrt/` 下的 uci 配置存储**
  （不触碰厂商 `conf/`、校准、环境变量区；删除该目录即回到无持久化状态）。
- U9（备用固件）不在本阶段范围内；U7 是主用且当前运行固件（用户确认）。
- 逻辑 MTD 表（12 MiB `fs0` 预算等）来自用户提供的 U7 运行时证据；编程器文件
  与物理芯片的映射仍未独立核验，不要把 16 MiB 文件直接整片回写。

## 目录结构

```
openwrt-port/
├── README.md              ← 本文
├── build/                 ← 可复现构建流水线（fetch / host tools / 交叉组件 / 组装）
├── overlay/               ← 合入根文件系统的 OpenWrt 层文件
├── target/                ← OpenWrt 源码树覆盖层（v25.12.6 约定）
├── docs/port-status.md    ← 阶段矩阵、阻塞项、后续路线
└── tests/                 ← 离线单元测试
```

相关分析文档：[`../analysis/openwrt-u7-porting.md`](../analysis/openwrt-u7-porting.md)
（移植策略与证据边界）、[`../analysis/u7-os-options.md`](../analysis/u7-os-options.md)
（构建系统比较；用户已指定 OpenWrt）、[`../analysis/README.md`](../analysis/README.md)
（全部静态分析索引）。
