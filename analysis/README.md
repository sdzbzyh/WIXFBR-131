# U7.bin / U9.bin 静态分析与解包记录

> 当前实施范围按用户指示切换为 U7-only；暂停对 U9 的新分析/读取/解包/比较/修改，直至用户明确恢复。U7 全面拆解、实机证据分层、可落地移植方案及下一轮交接清单见 [`U7-移植拆解与交接.md`](U7-移植拆解与交接.md)；LuCI 页面/RPC 能力判断与菜单收敛建议见 [`U7-LuCI-能力矩阵.md`](U7-LuCI-能力矩阵.md)；候选镜像重建的哈希、工具链与验证结果见 [`U7-候选镜像重建与验证.md`](U7-候选镜像重建与验证.md)。U7 Linux/Buildroot/OpenWrt 路线比较见 [`u7-os-options.md`](u7-os-options.md)，移植阶段与约束见 [`openwrt-u7-porting.md`](openwrt-u7-porting.md)。OpenWrt 移植的实现工程、Stage 1 候选镜像与复现构建见 [`../openwrt-port/README.md`](../openwrt-port/README.md)。

## 结论

按用户确认，仓库内 U7/U9 两份 16 MiB 原始文件是用编程器从设备中读出的镜像（不是我们下载的厂商升级包）；**U7 是主用且当前运行的固件，U9 是备用固件**（用户确认，未由我们在设备上独立核验）。读取的芯片/地址范围以及是否覆盖整颗 Flash 的每个地址，仍以当时编程器读出配置为准，目前仓库未记录该配置；这项未知不影响用户对逻辑主/备用角色的确认，但不能据此推断物理 Flash 芯片/分区映射。两份镜像都经 GitHub Actions 上的 `unsquashfs 4.7.5` 确认为**有效 SquashFS 4:0** 文件系统，压缩方式为 **LZMA**，块大小 131,072 字节。`root_inode` 是打包引用（metadata block offset + 块内偏移），不是直接字节偏移；`analysis/inspect_images.py` 已按该格式解析。

Actions 使用 root 权限静态解包，U7、U9 均以状态码 0 完成，包含的设备节点也都成功创建。没有执行固件程序、挂载镜像或启动模拟器。完整文件树以保留 Unix 文件类型、权限、数字 UID/GID、mtime、ACL 和扩展属性的 tar.gz 存档提交于 `analysis/rootfs/`。Actions 按路径排序成员，并从 PAX 元数据中排除易变的 atime/ctime，使归档可重复生成：

| 镜像 | inode / tar members | 普通文件 | 普通文件字节数 | 目录 | 符号链接 | 字符设备 | 块设备 | 压缩归档大小 | SHA-256 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| U7 | 795 | 526 | 26,128,423 | 74 | 157 | 31 | 7 | 10,019,058 | `0c44a0efea617551c99b7d831715c26f578cacacc14dfdded43a05ae8965ac98` |
| U9 | 793 | 524 | 26,122,857 | 74 | 157 | 31 | 7 | 10,016,651 | `48cb4dfb1ea8aacc67f0130f214dc106e7c65084a18bcfa775b65f8c1e1f18a2` |

恢复完整目录树（需要 GNU tar）：

```sh
mkdir -p /tmp/U7-rootfs /tmp/U9-rootfs
tar -xzf analysis/rootfs/U7-rootfs.tar.gz -C /tmp/U7-rootfs
tar -xzf analysis/rootfs/U9-rootfs.tar.gz -C /tmp/U9-rootfs
```

两个树都含启动日志提到的 `/boot/uImageWP`、`/boot/uImageNP`、`/boot/macxvi350.bin`。它们还包含 `etc/passwd`、`etc/server.pem` 等固件原始配置/证书文件；按你的要求完整归档已提交。注意该 GitHub 仓库目前是公开的。

## 原始镜像指纹与 SquashFS 字段

| 文件 | 大小 | SHA-256 | inode 数 | `bytes_used` | 创建/追加时间 |
|---|---:|---|---:|---:|---|
| `U7.bin` | 16,777,216 字节 | `50b244829be1c7cdc3c1dcfaa341cd7fa1a31fcd1c0893146bddf5067f3a0c7e` | 795 | 8,724,885 字节 | 2013-06-07 02:34:30 UTC |
| `U9.bin` | 16,777,216 字节 | `334bf0ee1ab50bdcfafaf6a1a65ed266dea6b5b27ada864f2f72369e848635f6` | 793 | 8,724,402 字节 | 2011-11-18 09:15:10 UTC |

两者均以 `hsqs` 开头，主/次版本为 `4.0`，compression ID `2` 对应 LZMA。两个镜像在相同偏移共有 6,862,626 个字节；最大共享区段为 `0x5a–0x617d4`（399,226 字节）及 `0x853000–0xc00000`（3,854,336 字节）。完整区域列表和打包 root inode 字段见 `analysis/manifest.json`。共享区域含填充值，不可直接等同于相同文件。

## U-Boot 内核镜像

启动日志表明设备使用 U-Boot 1.3.4、MIPS 4KEc、Linux 2.6.29.4。已从 U7/U9 中定位 4 个 U-Boot legacy kernel image，验证 header CRC 与 payload CRC，再解压 gzip payload：

| 输入 | 偏移 | 路径 | gzip payload | 解压后 raw 大小 | 构建标识 |
|---|---:|---|---:|---:|---|
| U7 | `0x3b1e11` | `/boot/uImageWP` | 1,449,936 字节 | 3,287,472 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#200` / 2013-06-07 |
| U7 | `0x23c856` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#199` / 2013-06-07 |
| U9 | `0x3b198d` | `/boot/uImageWP` | 1,449,935 字节 | 3,287,472 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#200` / 2011-11-18 |
| U9 | `0x23c3d2` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#199` / 2011-11-18 |

原始 `.uImage` 和解压后的 `.kernel.bin` 位于 `analysis/extracted/`；CRC、哈希、load/entry 地址和版本字符串见 `analysis/extracted/manifest.json`。U7/U9 同类内核主体高度一致：NP 有 157 个不同字节、WP 有 140 个不同字节。逐段差异与两侧 ASCII 上下文由 [`compare_kernel_payloads.py`](compare_kernel_payloads.py) 重新生成到 [`kernel-payload-comparison.txt`](kernel-payload-comparison.txt)；可见差异落在构建 banner、版本/修订与日期字符串附近，但该观察不证明配置、代码语义或启动行为等价。raw kernel 没有 ELF 符号表，不是 C 源码；进一步反汇编需适配 MIPS 的工具链。

## WiMAX processor 文件

`/boot/macxvi350.bin` 在 U7 和 U9 中均为 2,125,688 字节，SHA-256 相同：`8bf6fd1a2db30adbe097fc7a335a0d807a2c664ab61bec851beaed412386af3a`。它不以 ELF magic 开头，前几条字节按大端 MIPS 指令可解为 `lui`、`ori`、`lw`、`addiu`、`sw`，与启动日志“加载到 `0xBFC00000` 并启动 WiMax Processor”相符；尚未做完整反汇编。

## 完整 rootfs 文件级清单与 U7/U9 差异

`analysis/inventory_rootfs.py` 对已归档的两个完整 rootfs 执行只读清点：记录 tar 成员的类型、权限、UID/GID、大小、哈希，以及识别出的 ELF 架构。`analysis/rootfs-inventory.json` 保存逐路径结果和比较。两版本有 **763 个路径在类型/权限/内容（或符号链接目标）上相同、30 个已存在路径内容或大小不同、U7 独有 2 个路径、U9 独有 0 个路径**。两个 U7 独有项是模块目录中的 `modules.devname`、`modules.softdep` 空文件。

30 个变化路径包括 BusyBox、lighttpd、OMA、WiMAX 管理程序和状态工具、两份内核 uImage、RT3052 iNIC 模块、Beceem/BCS 驱动、部分 Web 服务器模块及配置。U7/U9 的嵌套 OpenWMX JFFS2 镜像各有不同的原始 SHA-256；但下面解析后四个 JFFS2 文件系统的路径、类型、权限、链接目标和文件内容完全一致。因此版本差异主要是发行版层的二进制/配置构建差异，不能把文件系统的字节级不同误判为 Spanish/MXIC 配置不同。

## ELF、工具链与内核模块清单

`analysis/analyze_binaries.py` 使用 pyelftools 解析归档中的 ELF，不运行其中的程序。报告 `analysis/elf-inventory.json` 对每个 ELF 保存哈希、类别、端序、类型、MIPS flags、入口、动态库依赖/解释器、模块 `.modinfo`、关键节区、已定义符号和未定义导入符号名。U7、U9 各发现 **152 个 ELF：67 个 ET_EXEC、59 个 ET_DYN、26 个 ET_REL**；全部为 **32 位大端 MIPS**，动态程序使用 `/lib/ld-uClibc.so.0`，内核模块 `vermagic` 均指向 **Linux 2.6.29.4、MIPS32_R2、32BIT**。抽样确认 MIPS ABI 为 o32、soft-float。

厂商模块导入的非通用符号也暴露了移植耦合：WiMAX `drxvi314_*.ko` 依赖 `bcmflash_raw_{read,write,writenoerase}`、`WrapperOfCacheHitInvalidate` 和 `bcm_do_mirror_for_wimax`；`veosm_*.ko`/`bcm_gdma.ko` 依赖 `shm_lock`、`register_shm_func_handler`、`bcm_memcpy_gdma`、`bcm_do_mirror_for_veosm` 等私有共享内存/GDMA API；LAN 模块依赖 `bcm_do_mirror_for_lan`、`get_rectified_macaddr`。这些不是主线 2.6.29 ABI 外的普通网络接口，需在重写时替代其平台侧语义，而不是仅改 Kbuild 或 `vermagic`。

与移植相关的显著闭源/厂商模块包括 `drxvi314_{np,wp}.ko`（Beceem WiMAX 控制/基带侧）、`veosm_{np,wp}.ko`（模块元数据自述为 BCS5350 共享内存虚拟以太网）、`bcm_gdma.ko`、`bcmlan.ko`、`led_gpio.ko`、`watchdog.ko`、`rwmem.ko`、`mirrorDrv.ko`、`si3217x.ko`。还存在 Ralink RT3052 iNIC 模块和其 Wi-Fi 固件。内核模块均按旧 2.6.29.4 ABI 构建，不能直接装入主线 OpenWrt；其硬件操作和共享内存协议需要结合反汇编/设备树/实机资料重建，或由现代驱动替代。`led_gpio.ko` 与 `si3217x.ko` 的元数据标注 `All rights reserved`，不能假定其源码可再发布或移植。

## 嵌套 OpenWMX JFFS2（U7/U9 × SPANISH/MXIC）

每个 SquashFS rootfs 含两个 1,310,720 字节的大端 JFFS2 镜像：`boot/openwmx_Ulysses_SPANISH.jffs2` 与 `boot/openwmx_Ulysses_MXIC.jffs2`。用 `jefferson 0.4.8` 对四份镜像全部静态提取成功，每份包含 32 个文件系统成员（包括空目录）；四份提取树的完整树哈希均为 `fc438d41855939590c4e55ee90a5528995f09880437205b8657c435a22c5f036`。树内容已去重保存一次于 `analysis/nested/openwmx/`，每个输入镜像的原始 SHA-256 和提取成员逐项清单见 `analysis/nested/openwmx-manifest.json`。

四份镜像哈希：

| Rootfs / JFFS2 | SHA-256 |
|---|---|
| U7 SPANISH | `6ee75204ee618fcc31de50db5dd545b90bf4738c3d3411bb9efe5dd7f57abf22` |
| U7 MXIC | `cbc45fba1fb4de8bd65acc37d675864a906924f60dd8ad3598a6d55a907a0e9a` |
| U9 SPANISH | `5653c1219ef29a2a0c115f0e40201f623c912ab1c0c2090db8429825b66ceb39` |
| U9 MXIC | `3942b1c4ad3b4e9a312f04499de743eb0ab52b9224ca9aa7240595f9f565e82d` |

尽管输入 JFFS2 字节流不同，四者提取后的内容完全一致：包括 `cert/factory/` 的四个 WiMAX 信任根证书和 `oma/conf/` 配置/状态数据库；Spanish/MXIC 这两个标签在已提取文件树中没有呈现差别。空目录还包括 `bin`、`conf`、`oma`、`voip` 等。仓库保存一次去重后的提取树，而非重复四份相同文件；原始四份镜像则保留在完整 U7/U9 rootfs tar 中。

## Actions 记录与文件清单

- `.github/workflows/firmware-format-probe.yml`：安装并运行标准 `unsquashfs 4.7.5`，以 root 解包；提交完整 tar.gz 文件树与诊断日志，不另外上传 rootfs artifact。
- `analysis/actions-probe/U7-summary.txt`、`U9-summary.txt`：超级块验证。
- `analysis/actions-probe/U7-extract.txt`、`U9-extract.txt`：完整解包统计。
- `analysis/actions-probe/U7-files.txt`、`U9-files.txt`：深度最多 3 层的路径/大小列表。
- `analysis/actions-probe/tree-stats.txt`、`overview.txt`：文件数、字节数和退出状态。

## 可复现

在仓库根目录执行。前三个脚本只用 Python 标准库；后续分析依赖固定版本的 Python 包：

```sh
python3 -m unittest discover -s analysis/tests -v
python3 analysis/inspect_images.py
python3 analysis/inspect_images.py --json
python3 analysis/extract_uimages.py
python3 analysis/compare_kernel_payloads.py
python3 analysis/probe_kernel_config.py
python3 analysis/probe_build_sources.py
python3 -m pip install -r analysis/requirements-analysis.txt
python3 analysis/inventory_rootfs.py
python3 analysis/analyze_binaries.py
python3 analysis/extract_jffs2.py
python3 analysis/disassemble_kernel_entry.py
python3 analysis/disassemble_flash_tools.py
python3 analysis/disassemble_adjust_power.py
python3 analysis/disassemble_inic_driver.py
python3 analysis/disassemble_beceem_gdma.py
python3 analysis/disassemble_beceem_wimax.py
python3 analysis/disassemble_veoshm.py
python3 analysis/disassemble_wifi_startup.py
python3 analysis/disassemble_bcmlan.py
```

这些脚本处理归档/镜像中的数据，不执行任何固件二进制或模块。`analysis/disassemble_kernel_entry.py` 只用 Capstone 对已提取 raw kernel 的入口指令做静态解码，输出见 `analysis/kernel-entry-disassembly.txt`；不会模拟/执行指令。完整 SquashFS 提取用 Actions workflow 完成；离线单元测试覆盖 SquashFS 超级块字段、U-Boot legacy header/payload CRC、gzip 损坏输入与 U7/U9 差异区间；没有启动模拟器或加载固件模块。

双启动角色与 NP/WP 私有链路见 [`boot-architecture.md`](boot-architecture.md)。板级角色按用户确认记录为 BCS5350 主 SoC、RT3050F 附属芯片；`MGFS39E2527A-01` 已按用户确认型号记录为 Mitsubishi 2.5–2.7 GHz RF 功率放大器。原厂更新程序/射频功率工具的静态逆向见 [`flash-update-analysis.md`](flash-update-analysis.md)；RT3052 iNIC 的 MII/in-band 与模块层固件上传路径见 [`inic-driver-analysis.md`](inic-driver-analysis.md)，用户态加载、profile/E2P/MAC 准备链见 [`wifi-startup-analysis.md`](wifi-startup-analysis.md)；BCS5350 LAN/MDIO/AR8236 控制与共享内存限制见 [`bcmlan-analysis.md`](bcmlan-analysis.md)；Beceem GDMA/共享内存、NP/WP WiMAX 私有驱动的固件下载与 NVM/DSD，以及 VEoSHM 虚拟网卡数据路径和移植边界分别见 [`beceem-platform-analysis.md`](beceem-platform-analysis.md) 与 [`veoshm-analysis.md`](veoshm-analysis.md)。用户后来提供的 U7 候选实机输出补充了当次启动的 `/proc/cmdline`、`/proc/mtd` 和双 BeceemFlash MTD 实例；逻辑分区表已知，但 programmer 文件到物理芯片的映射、完整读写覆盖范围与安全恢复链仍未知。详细实机信息见 [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md)。NP/WP 内核的标准 IKCONFIG marker probe 记录见 [`kernel-config-probe.txt`](kernel-config-probe.txt)。完整板级证据及移植限制见 [`board-hardware.md`](board-hardware.md)；串口被动采集、U-Boot/Linux 只读信息清单及避免启用写入环境的方法见 [`serial-access-plan.md`](serial-access-plan.md)。针对 `sdzbzyh/uboot-qsdk12.5-build` 九个分支的 uBootKit/WIXFBR-131 兼容性审查见 [`ubootkit-compatibility.md`](ubootkit-compatibility.md)。第三方固件可行性评估见 [`third-party-firmware-assessment.md`](third-party-firmware-assessment.md)。
