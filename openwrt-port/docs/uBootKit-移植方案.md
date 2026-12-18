# WIXFBR-131 OpenWrt + LuCI + uBootKit 移植方案（中文）

> 本文是本阶段（OpenWrt 为主系统 + 简体中文 LuCI + uBootKit 功能移植 + 编程器镜像交付）的设计锁定文档。
> 所有决策以本文为准；变更需在本文追加修订记录。
> 关联仓库：`sdzbzyh/uboot-qsdk12.5-build`（下称 uBootKit 仓库，已审阅其全部 9 个分支）。

## 一、目标与验收标准

1. **简体中文 LuCI 为设备主 Web**（uhttpd，TCP 80），开机即用，默认语言 `zh_cn`。
2. **厂商 Web 作为 LuCI 下的入口**：原厂 lighttpd 界面迁至 TCP 8080，LuCI 菜单与 uBootKit 维护站均有入口链接。
3. **OpenWrt 为主系统并承接原机功能**：U-Boot/内核/驱动/厂商守护进程（NP/WP、WiMAX、WiFi、LED、telnetd 等）全部保留并由 OpenWrt 风格服务层（init.d/uci/ubus）管理；原机功能在 LuCI 中有状态与入口。
4. **uBootKit 可移植功能全部移植**：保持其 Web 界面风格（Argon 风格、深色优先、蓝色强调、侧边导航、卡片布局、明暗主题、移动端适配）与可实现的功能入口；移植到 Linux 侧由 CGI/脚本实现（本设备 U-Boot 不可重建，故在 OpenWrt 用户态承接同等功能）。
5. **最终产物仍为编程器写入格式**：16 MiB 全片镜像（与 U7.bin 同布局约定），由用户自行刷写。
6. **本地产生的所有内容入库**：脚本、CI 产物、根文件系统切片、日志、文档全部提交到本仓库，防沙箱回收丢失。
7. **文档全部以中文撰写**。

## 二、总体架构

### 2.1 分层（自下而上）

| 层 | 内容 | 来源 |
|---|---|---|
| 内核/驱动 | U7 2.6.29.4 vmlinux/uImageNP、全部 .ko（iNIC/bcmlan/veosm/gpio/led/voice） | 原样保留（Stage-1 契约不变） |
| 基础用户态 | busybox(1.16.1)+modprobe+telnetd+dhcpd+lighttpd、厂商守护进程、`/www` 厂商页面、`/etc`、`/bin`、`/root` | 原机根文件系统（1380 文件） |
| OpenWrt 核心 | `uci`(+持久化包装)、`ubus`/`ubusd`、`jshn`、logread 兼容、`/etc/init.d` 服务层、`/etc/config`、banner | 自建组件（zig 静态 MIPS32R2 BE）+ Actions 构建产物 |
| **Web 栈** | `uhttpd`(80) + `rpcd` + LuCI（`luci-base`、主题、`luci-i18n-base-zh-cn`） | GitHub Actions 完整 OpenWrt 构建（v25.12.6 + luci feed）提取 |
| uBootKit 维护站 | `/ubootkit/` 静态页（Argon 风格）+ CGI 后端（busybox sh）实现其 API 契约 | 移植自 uBootKit 仓库 `assets/pa220-fsdata/`（本仓库 `openwrt-port/vendor/ubootkit-ui/`） |
| 厂商 Web | lighttpd 迁移至 8080（包装器注入端口），`msg_center` 启动命令零改动 | 原机 |

### 2.2 端口与进程规划

| 端口 | 服务 | 说明 |
|---|---|---|
| 80/tcp | uhttpd | LuCI（主系统 Web，简体中文）；`/ubootkit/` 维护站同挂其下 |
| 8080/tcp | lighttpd（包装器改写配置） | 原厂 Web（`msg_center` 启动命令保持 `lighttpd -f /mnt/jffs2/conf/app/lighttpd.conf` 不变，包装器在 exec 前生成改写版配置至 /tmp 并注入 `server.port=8080`） |
| 23/tcp | telnetd | 原机保留（BusyBox） |
| 67/udp | udhcpd(1.16.1) | 原机 DHCP 服务保留 |
| 53 | dnsmasq（可选后续） | 默认不启，避免与原机服务冲突 |

### 2.3 启动契约（不得破坏）

inittab：`::sysinit:/setup_np.msh` → `::sysinit:/etc/openwrt.rc` → `ttyS0::respawn:-/bin/ash`。
`setup_np.msh`（厂商）→ 硬件/WiFi/WPS/mdev/msg_center 全保留；`/etc/openwrt.rc`（本项目）负责：
OpenWrt 环境（/var、/tmp/run、uci 持久化存储种子）、服务层启动（uhttpd、rpcd、lighttpd 包装、8080 重定向种子）、9x-uci-defaults 执行。

### 2.4 持久化

- 唯一持久写入区：`/mnt/jffs2/openwrt/`（uci config 存储、应用状态）。
- uci 包装器：`/usr/bin/uci` → `uci-bin -c /mnt/jffs2/openwrt/config`（存在时）。
- uhttpd/rpcd 配置走 uci（`/etc/config/uhttpd`、`/etc/config/rpcd`），Luci 设置存 `/mnt/jffs2/openwrt/config/luci`。

## 三、uBootKit 功能移植矩阵

> 依据：uBootKit 仓库 `doc/pa220/FEATURE-MATRIX.md`、`doc/PA220-MAINTENANCE.md`、`doc/pa220/WEB-UI-DESIGN.md`、全部分支资产审阅。
> 本设备（WIXFBR-131，BCM5350/BCM6358，2.6.29.4）与其源设备（PA-220，OCTEON）硬件不同，移植原则：**功能语义等价，硬件路径按本设备实现；不适用者保留入口并明示原因**。

### 3.1 Web 页面/API 契约（uBootKit → 本设备 CGI 映射）

uBootKit 前端（main.js）依赖的 API 由 Linux 侧 CGI（`/ubootkit/api/`，busybox sh）实现：

| uBootKit 页面 | 其 API | 本设备实现 | 移植状态 |
|---|---|---|---|
| index（系统信息） | `GET /sysinfo` `GET /version` | 读 /proc/cpuinfo、/proc/meminfo、/proc/mtd、fw_printenv、板号（sysini/MIBIB） | ✅ 移植 |
| settings（设置） | 设置项 | hostname/时区（uci）、服务开关（init.d）、主题 | ✅ 移植 |
| backup（备份/恢复） | `/backup` `/restore/plan` `/mibib/reload` | 整片/分区 mtd 备份下载（只读 dump）、上传恢复（显式确认+读回校验，默认关闭） | ✅ 移植（写入口默认关闭） |
| env（环境变量） | `/env/list` `/env/set` … | `fw_printenv` 只读展示；编辑/重置入口保留但**默认禁用**（编译开关 `UBOOTKIT_ENV_WRITE`），启用需 uci 显式开启 + 二次确认 | ✅ 入口保留（默认只读） |
| mac（MAC） | `/mac/info` `/mac/set` | 各接口 MAC 展示（ethtool/ifconfig）；**设置入口不移植**（安全契约禁止 setmac；明示原因） | ⚠️ 只读 |
| network（网络） | `/network/info` `/network/set` `/network/reset` | 状态展示 + uci 网络参数编辑（IP/掩码/网关→重启网络服务） | ✅ 移植 |
| reboot（重启） | 重启动作 | `reboot`（显式确认） | ✅ 移植 |
| syslog（日志） | `/syslog/poll` | dmesg + /var/log + openwrt.log 轮询 | ✅ 移植 |
| webterm（Web 终端） | `/webterm/cmdlist` `/webterm/exec` `/webterm/upload` | 受限命令执行 CGI（白名单命令表 + 可选全 shell，`UBOOTKIT_WEBTERM_SHELL` 默认关） | ✅ 移植（默认受限） |
| firmware（固件上传/刷写） | `/upload` `/result` `/boot/plan` `/boot/apply` | 上传→校验（长度/魔数/sha256）→ plan 预览 → token 确认 → mtd 刷写 → 读回校验（`plan→token→apply→readback` 流程同 uBootKit） | ✅ 移植（用户显式操作；开机绝不自动触发） |
| uboot（Bootloader 更新） | `/uboot/plan` `/uboot/apply` | **入口保留，功能锁定**：本设备 U-Boot 为 BCS5350 专有、无重建产物、无救砖路径；页面明示“不支持/风险” | ⛔ 入口保留（禁用） |
| boot（启动管理） | `/boot/plan` `/boot/apply` | 启动项展示（fw_printenv bootcmd 等）；切换入口默认禁用（环境写风险） | ⚠️ 只读 |
| initramfs / cdt / ptable | `/repart/plan` 等 | ptable = /proc/mtd + 镜像布局展示 ✅；initramfs/cdt = OCTEON 专有，**不适用**（页面保留说明） | ⚠️ 部分 |

### 3.2 非 Web 功能映射

| uBootKit 能力 | 本设备承接 | 状态 |
|---|---|---|
| DHCP 客户端/服务 | 原机 udhcpd 保留；LuCI 状态展示 | ✅ |
| Ping/DNS/TFTP/wget | busybox + LuCI 网络诊断入口；tftp 工具随 busybox | ✅ |
| 镜像校验（CRC/SHA/MD5） | busybox sha256sum/md5sum + firmware 页校验链 | ✅ |
| SPI NOR 读/擦写 | mtd 分区备份/刷写（firmware/backup 页） | ✅ |
| 环境变量 | fw_printenv/fw_setenv（写默认禁用） | ⚠️ |
| 分区表 | /proc/mtd + ptable 页 | ✅ |
| LED/GPIO（fg2000-aw9523-led 分支经验） | led_gpio.ko + sysfs 提供状态入口（禁止 adjust_power 等危险命令） | ⚠️ 只读 |
| I2C/EEPROM/RTC | 本设备无对应外设（PA-220 TLV EEPROM/CPLD） | ⛔ 不适用 |
| eMMC/USB/GPT | 本设备无 | ⛔ 不适用 |
| 9008/MBN/IPQ 专有 | 不适用（非高通平台） | ⛔ 不适用 |
| CI 验证方法（pa220-* workflows） | 移植为本仓库 GitHub Actions 构建+测试方法 | ✅ |
| 简体中文 LuCI（91-pa220-luci-zh、po2lmo 管线） | 移植同款 uci-defaults + i18n 构建 | ✅ |

## 四、GitHub Actions 构建计划

沙箱无 apt、网络受限；按用户授权使用 GitHub Actions 承担完整构建：

1. **Workflow**：`.github/workflows/openwrt-luci-build.yml`
   - 拉取 `openwrt/openwrt` v25.12.6 与 `openwrt/luci` 对应分支（feeds）；
   - 以本仓库 `openwrt-port/target/linux/wixfbr131/` 为目标（自定义 target：`ARCH=mips` `CPU_TYPE=mips32r2` `BOARD=wixfbr131`）；
   - 配置：`luci`（含 luci-base、luci-theme-bootstrap/argon 风格）、`luci-i18n-base-zh-cn`、`uhttpd`、`rpcd`、`rpcd-mod-file`、`uclient-fetch`、`libuclient` 等；
   - 构建 `make package/luci/compile` 级别产物 + `rootfs`（仅用作文件供体，不直接写设备）；
   - 打包：`rootfs-slice.tar.gz`（uhttpd/rpcd/luci/lmo/主题等文件树）、`*.ipk`、构建日志；
   - 用 `analysis/` 中的 `U7-rootfs.tar.gz` + `U7.bin` 运行 `assemble_image.py` 合成 16 MiB 编程器镜像；
   - **全部产物 git commit 回仓库**（`artifacts/openwrt-u7/`、`openwrt-port/ci-out/`），并上传 Actions artifact 双保险。
2. **本地备用路径**：`openwrt-port/build/build_web_components.py` —— 无 Actions 时以 zig 构建 uhttpd/rpcd（及 lua5.1 兜底 Luci），保证可复现。
3. 镜像合成与 17 项既有校验不变，新增校验：LuCI 中文 .lmo 存在、uhttpd 可执行、8080 包装器存在、ubootkit 站点文件齐全。

## 五、安全边界（沿用并扩展）

- 严禁执行/触发：`adjust_power`、`wifi_eeprom save`、`setmac`、`wifi_default.sh`、`SaveExtE2P`、`fwupgrade`、`fw_setenv`/`saveenv`（交互重定向除外的任何自动化）、任何 MTD/U-Boot 写入路径的自动触发。
- Web 写入类功能（firmware 刷写、backup 恢复）仅在用户浏览器显式确认（token 流）后执行，**开机/巡检绝不自动触发**；默认总开关 `ubootkit.write=0`（uci），=1 才开放写入口。
- 刷写操作由用户在自己的设备上完成；本项目从不向硬件写入。
- 启动契约（NP/WP、check_WP_NFS、iNIC、bcmlan）不得破坏。

## 六、交付物清单

| 交付物 | 路径 | 说明 |
|---|---|---|
| 编程器镜像 | `artifacts/openwrt-u7/U7-openwrt.bin` | 16 MiB 全片（布局契约见 README） |
| 根文件系统切片 | `openwrt-port/ci-out/rootfs-slice.tar.gz` | OpenWrt Web 栈文件树 |
| ipk 包 | `openwrt-port/ci-out/packages/` | 可重装组件 |
| uBootKit 维护站 | `openwrt-port/ubootkit/`（源）→ 镜像内 `/www/ubootkit/` | 页面+CGI |
| LuCI 集成 | `openwrt-port/luci/`（menu/acl/uci-defaults/i18n） | 简体中文主 Web |
| 测试 | `openwrt-port/tests/` | 17 项基础 + Web/集成扩展 |
| 文档 | `openwrt-port/README.md`、`openwrt-port/docs/*`、`artifacts/**/README.md` | 全中文 |

## 七、修订记录

- 2026-12-17：初版（完成 uBootKit 全 9 分支审阅、API 契约提取、架构锁定）。

## 十二、阶段 2 进展（2026-12-17）：U-Boot 侧逆向突破 + payload 脚手架

一次性构建路线的关键前提（厂商 U-Boot 符号直通）已突破，详见 `openwrt-port/uboot-port/RE地图.md`：

1. **全二进制为 gp 相对 PIC**——旧字符串 xref 方法失效的原因查明；`$gp = 0x9DC348CC` 钉死（408 槽位 100% 命中）。
2. **已证实符号**：`printf=0x9DC0D470`（341 次槽位引用互证）、`vsprintf=0x9DC0D1B8`、stdio 分发 `0x9DC0D3E4`。
3. **全量 xref 工作台**：`uboot-port/xrefs.json`（22 字符串 / 163 调用目标），续做逐符号机械化提取（清单见 RE地图 §五）。
4. **payload 脚手架落地**：`openwrt-port/uboot-payload/`（build.sh=zig mips32 BE 裸二进制已实证通过 476B、linker.ld=0x9E000000、va_table.h=证据分级地址表、mini_libc、shim）。
5. 架构不变：厂商 U-Boot 逐字节保留 + `sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000` 加载链（sqload 三参 [flash][path][mem]；go 须显式地址=实机勘误 2026-12-18）+ TFTP 盲恢复配方（见阶段 11/4 节）。

**剩余**：VA 表填空（8 组符号）→ 功能层拷贝移植（vendor/ubootkit-uboot 的 failsafe+net）→ env-hook/盲恢复配方入 manifest → CI 嵌入 `/boot/ubkk.bin` → 多轮复查。

## 2026-12-18 M1：网络栈整栈编译入载荷（本轮进展）

- **逐字移植**：`u-boot-2016/net/{tcp,httpd,telnetd,dhcpd,arp}.c` + `net/{tcp,arp}.h`（内部头为导出树缺失件，已从 u-boot-2016 原件补齐）→ `uboot-payload/src/vendor_net/`，零修改；来源见该目录 README。
- **shim 边界实测钉死**（compat/ + netglue.c）：mini libc（含 bcmp/strlcpy/strcasecmp/simple_strtoul）、mini printf（vsnprintf + capture 模式供 telnetd 捕获）、CP0 计时（160tick/µs）、bump 堆（0x9E200000+3MiB，free 不回收）、run_command→find_cmd(name) 单参+行+12 处理器直呼、net 核心（net_set_ether/net_set_ip_header_tcp/net_set_udp_header/udp 分发/ARP=真 arp.c）、编译器运行时（__udivdi3/__umoddi3）、gd/DECLARE_GLOBAL_DATA_PTR 桩、上传窗 0x9E500000–0x9E700000（避开载荷+堆）。
- **M1 集成**（main.c 照 uBootKit failsafe.c 接线）：env(IP/MAC)→net_init→eth_halt/init→tcp_start→httpd(:80，GET / 状态页)→dhcpd→telnetd(:23)→泵环 eth_rx()+tcp_periodic_check()。
- **验收**：ubkk.bin=49276B；e_flags arch=5（R1）；.text SPECIAL3=0；39/39 回归 OK。
- **已知缺口（M2）**：厂商 U-Boot（1.3.4 系）NetReceive 不识 TCP——收包需 **gp-slot 旋绕钩**（netglue_hook.c 已留槽位）；下一步 RE：eth 驱动 recv 内 NetReceive 调用现场的 gp 槽址 → 填 `VA_NETRECEIVE_SLOT` → 线上通。之后 M3=备份/还原/升级 UI（failsafe/modules 移植）。

## 2026-12-18 M2：收包钩=运行时自寻（本轮进展）

- **RE 勘误三条**（详见 RE地图 §十七）：0x9DC0135C=eth_hdr_size（非 DHCP handler）；0x9DC01A20/0x9DC02F78=死代码（旧顺藤计划作废）；find_cmd 表界来自槽值且文件区为 GOT 叠影（run_command 派发留首启实证）。
- **netglue_hook.c v2**：静态链断→运行时自寻。扫 recv 码的 gp 呼调对→非 libc 槽换 8 具转发适配器（手写汇编桥：保存 a0–a3/ra→hook_log_c 帧形判定→喂 net_rx_input→$t9=原入口 jr 转发）；首包命中印槽址自锁。VA_NETRECEIVE_SLOT 静态捷径保留（RE 钉到即免自寻）。
- **验收**：ubkk.bin=51524B；SPECIAL3=0；e_flags arch=5；39/39。
- **下一里程碑（M3）**：failsafe/modules 移植（backup/upgrade UI）；实机首启三读数=自测链 find_cmd 行/处理器、hook armed/命中槽、服务环就绪。
- **过程记录**：沙箱回收一次（git 重置分支基点、工作区文件存活）；恢复=fetch+reset --mixed+还删件+审差，全程零损失。

## M3：failsafe Web（备份/恢复/自更新）——2026-12-18 落地

**范围（用户 2026-12-18 确认）**：bootloader 变更/备份/还原 = U-Boot 侧 failsafe Web 职责；
最终成品无 /ubootkit/ 站点（LuCI 菜单保留）。

**落地清单**（ubkk.bin=141344B，R1 两清）：
- `src/vendor_failsafe/`：fs.c/fs.h/modules.h（真源逐字）+modules/misc.c（真源；25 URI 注册）
  + makefsdata + fsdata/（12 页 UI：index/backup/env/mac/mibib/network/sysinfo/syslog/uboot/webterm/reboot/settings）
  + **httpd-fsdata.c**（makefsdata 生成：400768B→80958B gzip；`is_gzip=1` 时浏览器 Accept-Encoding 直传压缩，
  非 gzip 客户端回落 gunzip（CONFIG_GZIP 未定义→暂 500，浏览器场景不受影响））。
- `src/failsafe_beceem.c`（自研，契约与 fsdata/main.js 逐行核对）：
  - **GET/POST /sysinfo**：`{devices:{spi:{present,size}},partitions:{smem:{present,parts:[{name,start,size}]}}}`
    → UI 目标下拉数据源；白名单六分区 fs0/uboot/jffs2/reserved0/env/reserved1（fs1=第二闪存待硬件确认）。
  - **POST /backup**（form: mode=full|range,target=smem:<name>,start,size）：HTTP_RESP_CUSTOM 流式
    （NEW 自拼头带 Content-Length/Content-Disposition→RESPONDING 逐 256KiB `sf read`→CLOSED 收尾）。
  - **POST /upload**（form: uboot=<file>,auto_reboot）：**PIN 门**（boot 串口印 4 位 PIN；
    `GET /unlock?pin=NNNN` 解锁后方可写）→校验（32K..256K+首指令 MIPS 复位桩形态）→
    `sf probe 0 0 0;sf erase 0xC00000 0x40000;sf write <buf> 0xC00000 <len>`（tftp_uboot 管线同径，**只写 uboot 分区**）→JSON。
  - **POST /result**：JSON `{status:success,info:{reboot:false}}`（重启走 /reboot 页显式触发）。
- main.c 泵区接线六注册（index/html/backup/sysinfo/misc/upgrade）——**接线保活是关键**
  （未接线时 --gc-sections 裁掉整个 fsdata：首版仅 +296B，接线后 141344B）。
- shim 新增：do_reset→run_command("reset")（/reboot 用户显式路径）。

**待移植（M3 后续）**：env.c（saveenv 走命令表）、upgrade.c 真源、mac/mibib/network/syslog/webterm 模块
（页面已可用、接口 404 直至移植）、gunzip 实装（tinf 级 inflate）。

## M3++：gunzip 实装+env 页——2026-12-18 续

- **compat_gunzip.c**：自包含 gzip/DEFLATE 解压器（puff 算法系：规范哈夫曼+动态/固定/存储块+
  gzip 头 FEXTRA/FNAME/FCOMMENT/FHCRC 跳过）；U-Boot 签名 `gunzip(dst,dstlen,src,ulong*)`。
  misc.c 的 `CONFIG_GZIP` 路径打通：非 Accept-Encoding: gzip 客户端不再 500，浏览器直传压缩不变。
  **主机侧往返测试 4/4 字节精确**（tests/test_gunzip.py：高熵 100K/长匹配 50K/混合 -1 级/1B 微件）。
- **验证器勘误**：payload ELF=**大端 MIPS**（EI_DATA=2），e_flags 须按 >I 解包=0x50001005
  （arch=5 EF_MIPS_ARCH_32 ✓）。小端解包读到的 0x05100050 为同字节序错觉，R1 判定一直为绿。
- **首启验证项（VV）**：VV-ENV-1=`env default -a` 命令存在性（set_default_env shim 走它）；
  VV-ENV-2=`saveenv` 命令存在性（env.c 三个写点经 shim 走命令表）；VV-ENV-3=env blob 布局
  （env_import/export 的 name=value\0 族约定与厂商真实格式的一致性，env 分区备份还原闭环验证）。

## M4：telnetd/webterm 白名单 shell——2026-12-18 落地

**介入点（vendor 零改动）**：netglue run_command 在 g_cap_on（远端捕获上下文）时路由
`shell_exec`——telnetd（TCP:23）与 webterm（POST /webterm/exec）同走此门；
内部调用（备份 sf read、上传 sf write 等）g_cap_on=0 不受影响。
厂商 printf 不进捕获（陷阱④）→ 白名单命令全部自实现、输出走载荷 printf 可回传。

- **白名单 v1**（6 条，写类全拒）：help/version/printenv/get/echo/status。
- **src/shell_wl.c**：shell_exec+白名单表（cmd_tbl_t 形，ll_entry 宏直取→
  /webterm/cmdlist 自动=白名单清单）+环境 blob 解析（sf read 0xF80000 64K→
  name=value\0 对，crc 头宽容跳过，值经 VA_getenv 取实时）+webterm 外援
  （repeat 旗标 nop/json_escape/set_file_info_env/print_size/fw_dec 桩/**MD5**）。
- **捕获自锁陷阱**（已解）：printenv 的 sf read 若在 g_cap_on 下走 run_command 会被
  白名单拦——ubkk_cap_suspend/resume 包裹内部命令，sf 喂囑不进捕获。
- **webterm.c 逐字入树**（vendor_failsafe/modules/）：POST /webterm/exec（form cmd，
  __DO_REPEAT__/__CANCEL_REPEAT__ 特串）、POST /webterm/upload（上传窗+md5 信息展示，
  无 MMC 写）、GET /webterm/cmdlist（JSON）。qca_stubs/ 桩头（ipq_api/mmc/sdhci/part/
  md5/fw_dec）+cmd_tbl_t/ll_entry 入 compat/command.h（RE 对齐 usage@16/help@20）。
- **MD5 定谳**：G 函数=y&z 误写（应 y&~z）——与 kernel lib/crypto/md5.c 对拍揪出；
  主机已知向量 4/4（tests/test_md5.py）。call_func_capture 改 int 返回（webterm 赋值用）。
- **验证**：ubkk.bin=162096B SPECIAL3=0 arch=5，标记六项在 bin 实证，全测试 OK。

## Web 端实测修复 v7（LuCI themes/null）——2026-12-18

**实测报错**：`Unable to render any theme header template … themes/null/header …
Unable to load Lua runtime`。静态判读链（未盲试）：runtime.uc trycompile→init_lua→
dispatcher `require('lua')` 失败（ucode-mod-lua 本就不该用到）←主题路径 themes/null
←`uci.get('luci','main','mediaurlbase')`=null←**libuci 直读 /etc/config 无 luci 配置**。

**根因**=uci 配置存储分裂（两套库）：包装器/usr/bin/uci 写 jffs2 库
（`uci -c /mnt/jffs2/openwrt/config`）；LuCI 的 ucode uci 模块 `cursor()`=libuci
默认库 /etc/config。91-uci-defaults 写的 mediaurlbase 落在 jffs2 库，LuCI 永远看不见。
全站模板皆 .ut（零 .htm），"Lua runtime"是误导性尾巴。

**修复（v7，本地重建 build_tag=v7-local-20261218）**：
1. `overlay/etc/config/luci` 新增种子（mediaurlbase=/luci-static/bootstrap 等）——
   即使 jffs2 未挂载/未播种，主题也直接可渲染；
2. `openwrt.rc` 步骤 2 播种（cp -n 不覆盖既有）后 `mount -o bind` 存储覆盖
   /etc/config——读写侧合一；bind 失败退只读种子模式（可诊断可降级）；
3. 回归防护 tests UciStoreUnify×2（46/46 OK）。镜像核验：/etc/config/luci 在、
   bind 行在、uci-defaults 三件 755、cgi-bin/luci 755。


## 载荷写端多分区扩展（v7.2，2026-12-18）

**用户决策**：解除 M3 期"写端仅限 uboot 分区"边界，failsafe Web 刷写范围 =
uboot + fs0 + jffs2 + env（四分区）。防护不变加码：

| 键（formDataKey/别名） | 分区 | 偏移/大小 | 校验 |
|---|---|---|---|
| uboot / bootloader | uboot | 0xC00000/256K | 32K..256K + 首指令 MIPS 复位桩形态 |
| firmware / fs0 / rootfs | fs0 | 0x0/12MiB | 64K..12MiB + squashfs 魔数 hsqs/sqsh |
| jffs2 / config | jffs2 | 0xC40000/1280K | 4K..1280K + 0x1985 魔数或全 FF |
| env / u-boot-env | env | 0xF80000/256K | 128B..256K + VV-ENV- 头或全 FF |

流程：**PIN 门 → 尺寸/格式校验 → sf probe → erase 整分区 → write → 256K 分块回读校验**；
回读不符返回 verify mismatch 不算成功。仍仅用户点击触发，do_reset 仅经 /reboot。

内存分工（netglue 桩调整）：框架上传缓冲=**0xBE600000 起 12MiB**（厂商 tftp_fs0
载入区同址；旧 0x9E500000 2MiB 窗挡 12MiB 文件）；0x9E500000 窗改作回读 scratch。
R1 判定教训：逐字扫 opcode 0x1F 分不干净数据字面池（JSON 串/gzip fsdata 皆中招，
'\x7d\x7d\x00{'（'}}\0{'）恰合 RDHWR 编码）——R1 控制点=编译器标志
（-march=mips32）+asm 块无 R2 助记符（tests/test_uboot_payload.py 固化）。
