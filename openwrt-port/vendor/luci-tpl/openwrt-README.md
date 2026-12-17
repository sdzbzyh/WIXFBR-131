# PA-220 OpenWrt 覆盖层（sdzbzyh）

叠在原作者 `sdzbzyh/pa220-openwrt@801717ba`（OpenWrt v25.12.6，内核 6.12）上的一层修改。安装和升级都按 eMMC 的实际情况适配，不写死分区。现在保留 PAN-OS、OpenWrt 在 p3；以后整盘重新分区也能直接支持。配合本仓库的 U-Boot（v34 起）使用。

## 目录
| 路径 | 内容 |
|---|---|
| `build.sh` | 组装：clone 原作者仓库（固定提交）→ 复制 `files/` → 加入 `patches/` → 追加 diffconfig → 运行原作者的 `setup.sh`（clone OpenWrt、feeds、defconfig） |
| `files/` | 新增或替换的文件，路径与 OpenWrt 树相同 |
| `patches/1001…1010` | 改动原作者文件或 OpenWrt 文件的补丁。排在原作者的 `000x` 之后，作用在他改好的版本上 |
| `files/target/linux/octeon/patches-6.12/963-…` | 内核补丁，排在原作者的 950–962 之后 |
| `i18n/` | PA-220 LuCI 页面的中文（`pa220.zh-cn.po`），组装时由 `po2lmo.py` 编译成 `/usr/lib/lua/luci/i18n/pa220.zh-cn.lmo` |
| `ci/kmods-feed.sh` | CI：把本次构建的全部内核模块做成 apk 软件源（3 个 release） |
| `pa220.diffconfig.append` | 追加到原作者 `pa220.diffconfig` 的配置项 |
| `BUILD-REQUEST` | **只在用户同意构建后**才创建或修改；推送它会触发 CI 正式构建 |

`scripts/pa220-install-p3` 在组装时复制进镜像，路径是 `/usr/sbin/pa220-install-p3`。

## 设计原则：按磁盘的实际情况适配
所有工具都不预设分区表。它们先扫描 eMMC：读取 sysfs 里每个分区的起点和大小，再读每个分区开头 2 KiB，判断是 ELF、ext2/3/4（含标签）、FAT、全零还是其他内容。然后按内容找到 OpenWrt：

- **OpenWrt 根分区**：标签为 `rootfs` 的 ext4 分区；系统从磁盘运行时，就是当前正在运行的那个分区。
- **inroot 布局**：内核放在根分区内的 `/boot/vmlinux.oct3-mp`。分区号不限：保留 PAN-OS 时在 p3，整盘安装时在 p1，以后重新分区也一样能用。设备兼容版本 3.0。
- **split 布局**：原作者的方式，单独一个标签为 `boot` 的分区放内核。设备兼容版本 2.0。
- **其他所有分区**（PAN-OS、数据分区、raw 内核）都不会被写入。
- **别人的分区碰巧也叫 `boot` 时**：只要我们的根分区里有 `/boot/vmlinux.oct3-mp`，就一律算 inroot，不看其他分区的标签。在 RAM 里运行时（sysupgrade stage2、安装器），要判断一个 `boot` 分区是不是我们的，只以只读、不回放日志的方式（`ro,noload`）挂载它，看里面有没有 `/vmlinux.oct3-mp`；没有就不碰。PAN-OS 的实际分区标签（备份分析已确认）：p1 `maint`（ext2）、p2 `sysroot0`、p3 `sysroot1`、p5 `pancfg`、p6 `panrepo`、p8 `panlogs`（ext3），p7 是 swap。没有一个叫 `boot` 或 `rootfs`，所以不会和我们的分区混淆；上面的检查继续保留，作为保险。

内核命令行里的 `root=/dev/mmcblk0pN`，构建时的 p3 只是默认值。安装或升级时，这个数字会改成内核实际写入的分区号；U-Boot 的 `pa220boot` 启动时也会在内存里按实际加载的分区再改一次。

## 保留 PAN-OS 时的注意事项（2026-12 备份分析和 11-28 事件，见 `reports/pa220/LAB/REVIEW-1.md` §3、`reports/pa220/LAB/PANOS-BOOT-INCIDENT.md`）
1. **OpenWrt 在 p3 时，不要在 PAN-OS 里做软件升级或恢复出厂。** PAN-OS 有两个系统槽：p2 `sysroot0` 和 p3 `sysroot1`。它的升级会写入当前没在运行的那个槽，PAN-OS 从 p2 运行时就是 p3，也就是 OpenWrt。结果是升级失败，或者 OpenWrt 被覆盖。安装器在这种情况下会给出提示。
2. **SPI 区域重叠。** 我们的 U-Boot 环境变量在 0xe00000/0xe10000，正好落在 PAN-OS 认为的 `maint` 区（0x400000–0xed0000）里。这台机器 SPI 的 `maint` 区本来是空的（11-27 的 SPI 备份），所以我们没有覆盖 PAN-OS 的任何内容；只有 PAN-OS 主动写这一段时，环境变量才会被抹掉。U-Boot 读不到环境变量时会用默认值，默认的 bootcmd 仍然启动 p3，所以不会变砖，但自定义的设置（IP、bootcmd 等）会丢。
3. **维护模式里不要按 Factory Reset、Reinstall、Bootstrap、Bootloader Recovery。** 它们会格式化 sysroot 槽位（可能直接写 p3），其中某个操作还会以 `force` 调用下面的 U-Boot 安装脚本（待第三轮 L11 确认是哪个）。
   **PAN-OS 带的 U-Boot 安装脚本**（`uboot_flash_install`）会擦除 SPI 0x0–0x300000，其中包括我们 U-Boot 所在的 0x250000 起的区域。它只在存在 `/opt/dpfs/etc/uboot/uboot_install` 时才执行，平时不会触发，但不要在 PAN-OS 里升级 U-Boot。
4. **暂时不要启动 PAN-OS。** **不要在 U-Boot 启动管理里选 p2（PAN-OS `sysroot0`）保存，也不要手动 `pa220boot mmc 0:2` 或 `ext4load mmc 0:2 …; bootoctlinux …`**：这会用非 OEM 参数从非 ACTIVE 槽位启动 PAN-OS，和 11-28 那次要 Factory Reset 才恢复的事件几乎一样（`reports/pa220/LAB/PANOS-BOOT-INCIDENT.md`）。只看页面上的提示可以，不要保存。 以后要启动 PAN-OS 的前提见事件文档第 5 节。
5. p6 的 `/active` 现在指向 sysroot1，也就是 OpenWrt 的 p3。OEM U-Boot 只在我们的 U-Boot 损坏时才会运行，那时它会去 p3 找内核；第二轮分析显示它认识 ext4，默认内核名也是 `vmlinux.oct3-mp`，所以它很可能会用 PAN-OS 的参数（`init=/sbin/init_kf`）启动 OpenWrt 的内核（`reports/pa220/LAB/REVIEW-2.md` 3.2）。O2 起镜像里有 `/sbin/init_kf`（直接 `exec /sbin/init`），这种情况下不会因为找不到 init 而 panic。

## 改了什么（O1）
| 项 | 位置 | 说明 |
|---|---|---|
| 磁盘扫描和布局判断 | `files/…/lib/functions/pa220.sh` | `pa220_scan`、`pa220_probe`、`pa220_root_part`、`pa220_layout`；见上一节 |
| 安装器 | `files/…/usr/sbin/pa220-install`（整个替换原作者的版本） | 在 RAM 镜像里运行，先显示扫描结果和计划，再决定目标：①已有 OpenWrt → 原地重装（旧内核保留为 `.bak`）；②唯一一个空分区 → 装进去；③都没有 → 不自动选择，给出建议（PAN-OS 表下建议 `--part 3`）。也可以手动指定：`--part N`；`--whole-disk [--root-size MiB]`，即新建分区表，p1 放 OpenWrt、p2 作数据分区挂到 `/mnt/data`。写入非 OpenWrt 内容的分区要输入 `ERASE pN`，整盘要输入 `WIPE`。`--plan` 只显示不写。装完后，如果 U-Boot 环境变量能正常读回，就把 bootcmd 指向新分区，否则打印出命令 |
| sysupgrade | 1002、`pa220.sh` | 只改写正在运行的 OpenWrt 所在的分区。inroot：暂存旧内核 → 格式化（`-O ^64bit,^metadata_csum,^orphan_file`）→ 解开根文件系统 → 写内核（sha256 读回校验）和 `.bak`。split：内核写入 boot 分区（会先确认里面原来就有内核），根分区重建 |
| 镜像检查 | 1002 | 必须找到 OpenWrt 根分区；内核要有可修改的命令行；只接受 targz 镜像 |
| 兼容版本、`/boot` 挂载 | 1001、1002 | inroot 为 3.0，split 为 2.0；只有 split 布局才把 boot 分区（按标签找到）挂载到 `/boot` |
| U-Boot 环境变量 | 1003 | DTS：整片 SPI 仍为只读的 mtd0，另加可写的 `u-boot-env`（0xe00000）和 `u-boot-env2`（0xe10000）。uboot-envtools 按分区名配置 |
| `pa220-boot` | `files/…/usr/sbin/pa220-boot` | `status` 输出 JSON，包含分区表；`default kernel|pa220boot` 和 `once web|bak` 都针对**当前运行的分区**（`bak` 写成 `bakN`）。写入前要求环境变量能无 CRC 错误地读回，写入后再读回核对 |
| LuCI | 1004、`boot.js` | 系统 → PA-220 Boot：显示分区表（当前 OpenWrt 加粗，PAN-OS 分区标注），可以切换启动方式和设置一次性启动 |
| 旧镜像引导 | `scripts/pa220-install-p3` | 只用于没有本安装器的 RAM 镜像（例如原作者 v1.0.2-beta），固定装到 p3 |

一次性启动依赖 U-Boot v34d：它在倒计时前处理 `pa220_once`，先删除并保存，再执行。只接受 `web` 和 `bak1`…`bak9`，值不会被当作命令执行。v34c 没有这个功能，页面会把这些按钮隐藏。

## 改了什么（O2/O3，2026-12-07）
| 项 | 位置 | 说明 |
|---|---|---|
| QSGMII lane lock | 内核补丁 963（改原作者的 `arch/mips/cavium-octeon/pa220.c`） | 照 PAN-OS（`libports.so` `kingfisher_port_initialize`，PA-220 非加固型分支）：开机约 5 秒后检查两条 QSGMII 链路 4 个 lane 的 `PCS(link)_RX(lane)_SYNC_REG[BIT_LOCK]`；没锁上就把 `GSER0_DLM0_RX_RESET` 里该链路的位（link 0 = bit 0，link 1 = bit 8）拉高 10 ms 再放开，最多 3 次。状态：`cat /sys/module/pa220/parameters/qsgmii`；`echo 1 >` 它重新检查并复位，`echo 0 >` 只检查。内核参数 `pa220.qsgmii_fix`、`pa220.m1680_errata` 只能通过内核内置命令行设置（octeon 内核用内置命令行替换 U-Boot 传来的参数，补丁 120/958），也就是要重新构建。见 FINDINGS F1 |
| 电压监测 | 1005、`pa220.diffconfig.append` | 新的 `kmod-iio-max1363`（OpenWrt 没有这个包），DTS 加 `adc@35`（`maxim,max1139`） |
| `pa220-sensors` | `files/…/usr/sbin/pa220-sensors` | 只读：10 路电压（PAN-OS 的 PA-220 表，通道、分压和上下限）、hwmon 温度、两路电源有无（CPLD reg 0x0a bit 1/2）、电源正常信号（CPLD reg 0x01）、QSGMII lane lock。`--tsv` 给 LuCI 用。0x48/0x49 只有加 `--lm75` 才读（原作者实测那里没有器件；O2 实测有两个 LM75，r14 起由 lm75 驱动读取） |
| LuCI | `sensors.js`、`luci-pa220-sensors.json`（菜单和 ACL） | 状态 → 电压与电源 |
| 中文 | `i18n/`、1006、`91-pa220-luci-zh` | `CONFIG_LUCI_LANG_zh_Hans=y`：镜像里每个 LuCI 包都带 zh-cn 语言包；原作者的 3 个页面、我们的启动管理和电压页、菜单标题都有中文（`pa220.zh-cn.lmo`，170 条）；首次启动把 LuCI 语言设为简体中文（系统 → 系统 → 语言 可改回） |
| `init_kf` | `files/…/sbin/init_kf` | 见上一节第 5 条 |
| 软件源 | 见下一节 | |
| `i2c-tools` | diffconfig | 只读检查用（`DEVICE-CHECK-2.md`） |

## 改了什么（r14，2026-12-07，O2 设备测试后）
依据 `reports/pa220/OPENWRT/O2-RESULTS.md`。

| 项 | 位置 | 说明 |
|---|---|---|
| **PAN-OS 分区不再被挂载** | 1010、`hotplug.d/block/20-pa220-usb-mount`、`93-pa220-emmc-nomount` | 原作者为 U 盘自动挂载打开了 block-mount 的 `anon_mount=1`，它会在每次开机时把**所有**未配置的分区读写挂载到 `/mnt/<设备>`，eMMC 上的 PAN-OS 分区（p1、p2、p5–p8）也在内（O2 中 p1/p2 的 sha256 变了）。现在 `anon_mount` 保持 0，只有 USB 总线上的块设备由 `20-pa220-usb-mount` 挂载；从旧系统保留下来的 `anon_mount=1` 首次启动时改回 0。`uci set pa220.defaults.usb_automount=0` 关闭 U 盘自动挂载 |
| apk 下载 GitHub 失败（步骤 8） | `files/package/libs/uclient/patches/100-…`、1007 | 真正原因：uclient 在一个 4096 字节的接收缓冲区内解析 HTTP 头，GitHub 302 带一行 4203 字节的 CSP 头，超过 4096 字节的头行永远解析不完，最后超时（exit 4）。改为 32 KiB；uclient `PKG_RELEASE=11`，高于官方源里同源码的包 |
| 软件源设置 | `pa220-feeds`、`init.d/pa220-feeds`、LuCI 系统 → 软件包 →“软件源（PA-220）…”按钮（r23 起；r14–r22 是单独的菜单项） | 设置存在 `/etc/config/pa220`（`feeds` 节，升级保留），`.list` 文件由它生成：GitHub 代理（ghfast.top、gh-proxy.com、edgeone.gh-proxy.org 或自定义前缀，只加在 `https://github.com/` 地址前，apk 仍校验签名）、本地/局域网 kmods 源、`pa220-feeds import <离线包>`、ImmortalWrt 开关、逐个连接测试 |
| 升级后自动重装软件包 | `pa220-pkgrestore`、`apk/commit_hooks.d/pa220-packages.sh`、`92-pa220-packages`、`init.d/pa220-pkgrestore`、`lib/upgrade/keep.d/pa220-packages` | apk 每次提交后记录与固件自带列表的差异（`+包[@标签]` / `-包`，`/etc/pa220/packages.user`，随“保留配置”升级保留）。新系统首次启动后在后台等待软件源可用（默认最多 1 小时），先整体安装，失败再逐个装；装不上的列在 LuCI 软件源页，可重试 |
| compat_version（步骤 9） | `init.d/pa220-compat` | 每次开机按实际布局校正（inroot 3.0、split 2.0），恢复旧备份带来的 2.0 不再阻止升级 |
| `.bak` 内核（步骤 10） | `lib/functions/pa220.sh` | `.bak` 改为**同一次构建的内核副本**（防内核文件损坏），不再保留旧内核，回退时内核和模块始终匹配 |
| PSU2 未安装（步骤 6） | `pa220-sensors`、`sensors.js` | 未安装的电源输入显示“未安装”，不再报“偏低” |
| LM75 | 1008、`kmod-hwmon-lm75`、1009 | DTS 加 0x48/0x49 两个 LM75，温度页显示“主板传感器 0x48/0x49（LM75）”，`pa220-sensors` 也列出（上限 60/70 °C）|
| 温度页 | 1009 | 标题只显示一次 |

## 改了什么（r14 之后的下一次构建，2026-12-07，r14 上机后的用户要求）

| 项 | 位置 | 说明 |
|---|---|---|
| 网口右灯默认“闪：有数据” | 内核补丁 964、1011、`99-pa220-leds-default` | 88E1680 page 3 reg 16 的右灯代码由 6（100/1000 Mbps 连接）改为 4（有数据时闪），左灯不变（0，连接）。内核默认、`99-pa220-leds`、LuCI 默认值和 `pa220-leds` 的缺省值一起改。从旧系统保留下来、仍是旧默认值 6 的设置首次启动时改为 4，只改一次（`pa220.leds.default_right`），之后在 LuCI 里再选 6 不会被改回 |
| 自动时区 | `pa220-tz`、`init.d/pa220-tz`、`94-pa220-tz`、LuCI 系统 → 系统 → 系统属性 →“时区（PA-220）”选项卡（r23 起；之前是单独的菜单项） | 开机联网后向公共 IP 地理位置服务查一次 IANA 时区（ipwho.is、ipapi.co、ip-api.com、worldtimeapi.org 依次尝试，该服务能看到公网 IP），用 LuCI 自带的时区表（`/usr/share/ucode/luci/zoneinfo.uc`）换成 POSIX TZ，写入 `system.@system[0].zonename/timezone` 并 reload。只在时区仍为出厂 UTC 或上次由它设置的值时才改：在 系统 → 系统 手动选择时区后自动停止；`pa220-tz enable` / LuCI 按钮可交回自动。查不到或返回未知时区时不改。时间本身仍由 sysntpd 同步 |
| 每核功耗限制 | 内核补丁 965 | Cavium SDK 的 `octeon-power-throttle` 移植到 6.12：`/sys/devices/system/cpu/cpuN/power_throttle/`（`percentage`、`default`、`state` 等）。默认不改寄存器，只有内核命令行给了 `octeon_power_throttle.start=<百分比>` 才设置。来源和取舍：`reports/pa220/LAB/openwrt/SOC-UNITS.md` |
| CN7130 单元报告 | `pa220-octeon` | 只读。用 devmem 读熔丝寄存器，显示这颗芯片的加密、大数乘法器、HFA、RAID、ZIP、L2 是否可用，以及内核已加载的 Octeon 加密驱动、硬件 RNG、功耗限制。`--tsv`、`--raw` |

`/etc/fw_env.config` 在首次启动时的 “Cannot parse config file” 来自上游：board.d 的 `05_fw_defaults` 早于生成该文件的 uci-defaults `30_uboot-envtools`，只在首次启动出现一次，无害。

## 改了什么（r15+，2026-12-08，报文处理单元和硬件加密，D-043）

| 项 | 位置 | 说明 |
|---|---|---|
| 路由/NAT 硬件快速路径（N1） | 内核补丁 966（`ethernet-flow.c`、`ethernet-flow-pkt.h`） | 对应 Cavium 闭源的 `ipfwd-offload` / 高通 QSDK 的 NSS/ECM 加速，但用内核标准接口：nf_flowtable 的硬件卸载（`ndo_setup_tc` + `TC_SETUP_FT`）。防火墙把已建立的连接交给驱动后，驱动直接在收包 WQE 上转发：不分配 skb，改 MAC、TTL/跳数、IPv4/IPv6 NAT 地址和端口，增量更新校验和，按需去掉/加上 802.1Q 和 PPPoE 头，经 PKO 直发（复用 961 的桥接快速路径）。计数和最后使用时间回报给 conntrack（`[HW_OFFLOAD]`）。SYN/FIN/RST、TTL 将尽、IP 选项、分片、超 MTU、组播、抓包中的端口、PKO 队列满一律走普通路径；每条流每 30 s 放一个包走普通路径，让网桥继续学习地址。开关：`/sys/module/octeon_ethernet/parameters/flow_offload`、每口 `ethtool -K ethX hw-tc-offload off`；计数：`…/flow_stats` |
| 防火墙默认开硬件卸载 | `99-pa220-flow-offload-hw`、firewall4 补丁 `100-pa220-hw-offload-per-device` | 首次启动设 `flow_offloading=1`、`flow_offloading_hw=1`（只在用户没改过时）。fw4 原来只要有一个口（WireGuard、USB 网卡）不支持硬件卸载就整体退回软件卸载；补丁改成只排除那几个口，其余照样硬件卸载 |
| LuCI 显示 | 补丁 1012（原作者 `pa220-net`、网络 → PA-220 性能） | 显示硬件卸载是否生效、在卸载的流数、转发包数、各类退回普通路径的原因计数 |
| `ethtool -S`（N2） | 内核补丁 967、`ethtool` | 每口 23 个 PIP/PKO 硬件计数器：`rx_64`…`rx_1519_max`、`rx_fcs_align_errors`、`rx_ipd_dropped_packets`（IPD 缓冲不够丢的）、`rx_runt`、`rx_oversize`、`tx_packets_hw` 等 |
| COP2 哈希模块（N3） | diffconfig | 预装 `kmod-crypto-{md5,sha1,sha256,sha512}`，在 octeon 上带 `octeon-md5/sha1/sha256/sha512.ko`（开机自动加载） |
| 硬件加密给用户态（cryptodev） | diffconfig：`kmod-cryptodev`、`libopenssl-devcrypto`、`openssl-util`；`pa220-crypto` | `/dev/crypto` 让 OpenSSL（OpenVPN、nginx、curl…）用内核里的 COP2 AES。`pa220-crypto status` 显示 COP2 驱动和引擎状态；`pa220-crypto engine on|off` 打开/关闭 OpenSSL 的 devcrypto 引擎（只用 AES-CBC/CTR，摘要仍在用户态算，小包时内核往返反而更慢）；`pa220-crypto bench` 对比软件和引擎速度。r23 起默认开（`96-pa220-crypto-engine`，实测 1 KiB 以上 COP2 快 5–10 倍，16 字节小块慢 4–5 倍）；用 `pa220-crypto engine off` 关掉后，选择记在 `pa220.crypto.engine`，升级后保持 |
| 温度保护 | `pa220-thermal`、`init.d/pa220-thermal`、`95-pa220-thermal`（用 965） | PA-220 无风扇。CPU 核心温度（TMP421 远端二极管）到 90/95/100 °C 时把 4 个核的功耗上限降到 80/60/50 %，降回 85/90/95 °C 以下逐级恢复。阈值取 PAN-OS 告警（80/90 °C）之上一级，正常使用不会触发。设置：`/etc/config/pa220` 的 `thermal` 段（`enabled`、`levels`、`hyst`、`interval`）；`pa220-thermal status` |
| 上机自检（N4） | `pa220-check` | 只读。一条命令检查：固件版本、8 个 OCTEON 口、QSGMII 锁定（963）、`ethtool -S`（967）、硬件流卸载是否生效（966、fw4 是否退回）、8 个 COP2 驱动自检、`/dev/crypto`、硬件随机数、功耗限制和温度、时区/LED、U-Boot 环境、kmod 源。`-q` 只显示问题。测试步骤：`reports/pa220/OPENWRT/R15-DEVICE-TEST.md` |

## 改了什么（r23，2026-12-08，迁移前最后一轮，D-044）

| 项 | 位置 | 说明 |
|---|---|---|
| 时区移进“系统属性” | `luci-patches/0001`、`www/luci-static/resources/pa220/tz.js` | 原来的“系统 → 时区（PA-220）”菜单项去掉，内容（状态表、立即查询、自动开/关）变成 系统 → 系统 → 系统属性 的“时区（PA-220）”选项卡。查询或打开自动后时区变了，页面会重新加载，免得“常规设置”里还显示旧时区、保存时又写回去 |
| 软件源变成“软件包”页上的按钮 | `luci-patches/0002`、`www/luci-static/resources/pa220/feeds.js` | 原来的“系统 → 软件源（PA-220）”菜单项去掉；系统 → 软件包 的“配置 apk…”后面加“软件源（PA-220）…”按钮，打开对话框（代理、本地源、ImmortalWrt、升级后重装、连接测试），“保存并应用”走 LuCI 正常的应用/回滚流程 |
| LuCI 补丁的打法 | `build.sh`、`luci-patches/*.patch` | LuCI 是 feed，不在 setup.sh 打补丁的 OpenWrt 树里。`build.sh` 在 setup.sh 装好 feeds 之后对 `feeds/luci`（OpenWrt 25.12.6 固定的提交 `75a306df`）打补丁，打不上就停止构建；CI check job 每次推送都实际跑一遍。注意：用 apk 单独升级 `luci-mod-system` / `luci-app-package-manager` 会换回官方页面（选项卡和按钮消失，功能和命令行不受影响），系统升级后恢复 |
| 带 `~` 的模块包 | `ci/kmods-feed.sh`、`pa220-feeds`、`build.sh` | 第 4 个源 `kmods-d`，见下文“软件源”。`pa220-feeds import` 也接受没有 `kmods-d` 的旧离线包 |
| 网口连接中断（F7） | 内核补丁 968 | 88E1680 的中断线接在 GPIO 6（低电平有效，8 个口共用）。板级代码打开每个口的连接/速率/双工中断（page 0 reg 18 = 0x6400），中断线程读各口 reg 19 清中断，有事件的口立即触发 phylib 状态机。轮询（1 秒）照旧保留作后备：连续 50 次中断都没有口事件就关掉中断只靠轮询。参数 `pa220.link_irq=0` 关闭；`/sys/module/pa220/parameters/link_irq_state` 显示状态和计数，`pa220-check` 也显示 |
| 温度保护的百分比（修正，r23 上机后再更正） | `pa220-thermal`、`pa220-check` | 965 的 `percentage`、`default` 都是 MAXPOW 的百分比。这颗 CN7130 上 `default`（MAXPOW − HRMPOWADJ，出厂上限）= 70，开机后 `percentage` = 196（POWLIM 为 0xff，高于上限）；不开 override 时硬件按出厂上限封顶（SDK 驱动 `set_powlim` 的逻辑），所以实际是出厂上限的 100 %。r22 把 80/60/50 直接写进 `percentage`（= MAXPOW 的 %），一级等于没限（80 被截到 70），二、三级是出厂上限的 86/71 %。r23 起按出厂上限算：80/60/50 % → 写 56/42/35。r23 第一次的显示用错了基准（显示成“280 %”），已改为按封顶后的实际值显示，例如“100 % of the factory limit (percentage 196, default 70, of MAXPOW)” |
| 加密引擎默认开 | `96-pa220-crypto-engine`、`pa220-crypto` | 见上表“硬件加密给用户态” |
| F8（第二条 I2C） | 不改 | U-Boot 扫描 bus 1 没有任何设备，结论：PA-220R 才有，本机没有（`reports/pa220/LAB/openwrt/FINDINGS.md`） |

## 软件源（apk）
镜像只预装必需的东西，其余用 `apk add` 或 LuCI 的“软件包”装。`pa220-feeds` 显示当前的软件源，`pa220-feeds help` 说明哪些能用、为什么。设置也可以在 LuCI 的 系统 → 软件包 里点“软件源（PA-220）…”改（r23 起，对话框）。

| 软件源 | 文件 | 说明 |
|---|---|---|
| OpenWrt 25.12.6 官方 base、packages、luci、routing、telephony、video | `distfeeds.list`（base-files 生成） | 所有用户态软件包。官方 OpenWrt 密钥签名 |
| 本次构建的内核模块 | `pa220-kmods.list`（地址在 `/usr/share/pa220/feeds/kmods.urls`，`pa220-feeds` 按代理/本地源设置生成） | `CONFIG_ALL_KMODS=y`：所有内核模块都编译，CI 放进 4 个 release（`<tag>-kmods-a/b/c/d`，每个都有签名的 `packages.adb`；r22 及以前是 3 个）。只有它们和这个内核匹配（内核是原作者改过的，vermagic 是本次构建的）。用本次构建的密钥签名，镜像里有对应的公钥（`/etc/apk/keys/public-key.pem`），所以每个镜像只信任自己那次构建的模块源，不需要长期保存私钥 |
| 官方 target 源（`targets/octeon/generic/packages`） | `distfeeds.list` | 首次启动时注释掉（`90-pa220-feeds`）：里面的 `kernel` 包属于官方内核，apk 会想把我们的换掉 |
| ImmortalWrt 25.12.2 packages、luci | `immortalwrt.list`（`pa220-feeds` 生成），密钥 `immortalwrt-25.12.pem` | 默认关闭，`pa220-feeds enable immortalwrt` 或 LuCI 打开（O2 实测可用）。打开后是带标签的源：只有明确要求时才从这里装（`apk add luci-app-xxx@immortalwrt`），`apk upgrade` 不会用它替换 OpenWrt 自己的库。需要 ImmortalWrt 独有内核模块的包用不了 |
| coolsnowwolf/lede | — | 不能用：它是 opkg/ipk、自己的旧内核和基础库，apk 装不了。需要的包只能放进下一次构建里从源码编译 |

GitHub release 会把文件名里的 `~` 和 `:` 改成 `.`，apk 就找不到这些文件了（版本号里带 `~` 的约 50 个模块：mt76、ath10k-ct、rtl8812au-ct、nat46、mtd-rw……）。r22 及以前这些包不放进源；r23 起它们放进第 4 个源 `kmods-d`：它的索引用 apk 3 的 `--pkgname-spec '${name}-${hash}.apk'`，告诉 apk 按“包名-哈希”取文件，文件也照此改名，文件名里就没有 `~`/`:` 了（`ci/kmods-feed.sh`；构建时用本次构建的 apk 从这个索引真的取一个包做测试，结果在构建记录的 `kmods-d fetch test` 行）。离线包 `<tag>-kmods.tar.gz`（4 个源，`pa220-feeds import` 用）也放在主 release 里。

## 构建
本地：`openwrt/build.sh /path/to/work && cd /path/to/work/openwrt && make download && make -j$(nproc)`

CI：`.github/workflows/pa220-openwrt.yml`
- `check` job：每次推送都运行，做组装、defconfig、配置项核对和主机测试。
- `build` job：只在 `BUILD-REQUEST` 变化时运行。镜像发布到 GitHub pre-release，内核模块源发布到 `<tag>-kmods-a/b/c/d` 四个 pre-release（离线包 `<tag>-kmods.tar.gz` 在主 release），sha256 清单、模块数、未编译成功的模块包（`IGNORE_ERRORS=m`，只对模块包生效，镜像里的包必须编译成功）提交到 `reports/pa220/OPENWRT/builds/`。

## 测试
- `bash tests/host/pa220-openwrt-lib/run.sh`（91 项）：分区探测；PAN-OS 表、整盘、split 三种磁盘上的布局判断；命令行；镜像检查；各布局的 sysupgrade（用替身代替真实的 mount 和 mkfs）。
- `bash tests/host/pa220-openwrt-lib/install.sh`（60 项）：安装器的自动选择、确认、拒绝和整盘重分区；p3 是装有 PAN-OS 的 `sysroot1` 时的专门提示。测试用的 PAN-OS 分区表按备份实测值。
- `bash tests/host/pa220-openwrt-lib/boot.sh`（42 项）：`pa220-boot`，用真实的 v34c U-Boot 二进制模拟 SPI；覆盖 PAN-OS 表、整盘和 split 布局。
- `sh tests/host/pa220-once/run.sh`：U-Boot 的 `pa220_once_hook()`。
- CI 的 kernel p3 inspect：用 v1.0.2-beta 的真实内核测试命令行搜索，偏移 5155。
- `sh tests/host/pa220-sensors/run.sh`（18 项）：`pa220-sensors`，用假的 sysfs 和 devmem（含 PSU2 未安装、LM75 hwmon）。
- `sh tests/host/pa220-feeds/run.sh`（33 项）：`pa220-feeds`，代理、自定义前缀、本地源、离线包导入（含 r23 的 `kmods-d`）、ImmortalWrt、连接测试。
- `sh tests/host/pa220-check/run.sh`（43 项）：`pa220-check`（假 sysfs/ethtool/nft/uci；965 按出厂值的百分比、968 状态）、`pa220-crypto engine on/off`、`96-pa220-crypto-engine`（首次启动打开、升级后保留用户的选择）。
- `sh tests/host/pa220-thermal/run.sh`（21 项）：`pa220-thermal`，按本机读数（`percentage` 196、`default` 70）的分级、回差、恢复和显示（含 override）。
- `sh tests/host/pa220-pkgrestore/run.sh`（24 项）：安装/删除 → 升级 → 首次启动 → 等网络、锁、缺包 → 重试的完整流程（假 apk 会调用真实的 commit hook）。
- `sh tests/host/pa220-usb-mount/run.sh`（9 项）：只挂 USB，不碰 eMMC。
- `node tests/host/pa220-luci/feeds-view.js`（13 项）：LuCI 软件源模块在模拟环境中渲染，r23 起含对话框和“保存并应用”。
- `sh tests/host/pa220-tz/run.sh`（21 项）：`pa220-tz`（假 uci、假查询服务；JSON/纯文本/键值三种回答、未知时区、HTML 错误页、手动时区不改、开关、重试）、`94-pa220-tz` 和 `99-pa220-leds-default` 的一次性迁移。
- `sh tests/host/pa220-octeon/run.sh`（26 项）：`pa220-octeon`（假 devmem：加密开/休眠锁定/休眠解锁/Authentik、乘法器、HFA、RAID、ZIP、L2 满配和裁减、最高位为 1 的寄存器不溢出、devmem 读不到、没有 965）。
- `node tests/host/pa220-luci/tz-view.js`（10 项）：LuCI 时区模块（系统属性的选项卡），按钮命令都在 ACL 里，时区变了重新加载页面。
- `openwrt/i18n/po2lmo.py` 与 LuCI 的 `po2lmo.c` 逐字节一致（`pa220.zh-cn.po` 和 LuCI 自己的 `base.po` 都核对过）。
- 内核补丁 963：本机用替身头文件做过语法检查，完整编译在 CI。
- 上机：`reports/pa220/OPENWRT/O1-DEVICE-TEST.md`，O2/O3 新增项见 `O2-DEVICE-TEST.md`，r14 修复项见 `R14-DEVICE-TEST.md`。
