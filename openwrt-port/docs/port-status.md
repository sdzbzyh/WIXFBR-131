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

## 2026-12-18 载荷自测链 v3 —— find_cmd 死点定谳与修复（283e371）

**根因（capstone 反汇编 U7.bin 离线锤定）**：`VA_find_cmd=0x9DC0CE3C` 为真入口+4：
真入口 `0x9DC0CE38` 起 `lui $gp,3; addiu $gp,$gp,-0x3170; addu $gp,$gp,$t9`（cpload
三式），旧值缺 `lui` → gp 乱值 → 表槽取数垃圾 → 数据中止 → 暖复位。前函数 epilogue
（`jr $ra` @0x9DC0CE30）边界互证；0x9DC2CCF8 表区"叠影 soup"逐字复现=映射为真。

**P0 黄金态**：厂商代码入呼须携 go 时刻厂商 gp（P0 首呼印出并返回=P0 黄金态；
P1 起编译器挪用 $gp 作暂存器即死）。vacall 桩 v2：0x80 帧+s0-s7/fp/ra 全保存+
$28 入 clobber+gp 寄存器+双槽置厂商 gp；入口捕 gp 改纯汇编（"=m" 形式被编译器
址基址准备毁值，反汇编定谳）。

**形态审计定谳**：VA_puts/getenv/setenv/do_printenv/eth_* 簇全为中段错位——清零
禁用（bin 常量扫描零残留）：puts→printf；env→本地双槽解析+命令表 setenv 同步；
eth→vtable 直呼（dev/fn 指针三重校验，init@0x20/recv@0x24/send@0x28/halt@0x2c）。

**printf 悖论存档（实证>理论）**：0x9DC0D470 处反汇编=`lw $a0,-0x7fe0($gp)` 疑毁
fmt，实机两次正确印出我方串——机理未明，但 P0 条件可复刻即安全；自测链 gp/字现场
全打印，若再现异常一跑定位。

**载荷 v3**：ubkk.bin 172520B sha256=478d27719a7c957262a9dbc6fcfe899e265bf26f7ee7b218c137b9d79b04d977；
v7.4 镜像随片（build_tag=v7.4-local-20261218）；53/53 tests；提取核验全过。

## 2026-12-19 双案定谳收口 —— 真映射 v4 载荷 + LuCI null 崩修复（v7.5）

### 一、映射终审：真映射 VA = U7off + 0x9CFFA958（三锚定谳，全旧基作废）

实机 v3 自测链回传判读后，运行时字锚与 U7.bin 全文件唯一命中互证：

- **锚1**：实机 0x9DC0CE38 四字（0x24630001 0x10000016 0x26b3ffff 0x8e020000）
  在 U7.bin 唯一命中 **0xC124E0** → D = 0x9DC0CE38 − 0xC124E0 = **0x9CFFA958**。
- **锚2**：file 0xC0CE38 = VA 0x9DC07790（另一函数，非 find_cmd）与 file 0xC0CE38 区
  cpload 三式收敛 **gp=0x9DC34620** = 实机捕获 gp 精确吻合。
- **锚3**：printf 真身 file 0xC12B18 = VA 0x9DC0D470，教科书变参序言（0x448 帧+
  va_list 区+GOT 取 vsprintf），cpload 同收敛 0x9DC34620——**printf 悖论就此解剖**
  （旧反汇编看的是 file 0xC0D470=完全另一段码，从未执行过；实证>理论一锤定音）。

旧基 0x9D000000（早期）与 0x9CFFAC04（RE）全部作废；RE 全表 VA 恒偏 **+0x2AC**。

### 二、find_cmd 真身 = 0x9DC0CB90（v3 死点根因终审）

0x9DC0CB90 起全函数逐句实证 = u-boot-1.3.4 find_cmd：strchr(name,'.')→len；
gp−0x7964=**表起点槽 0x9DC2CCBC**、gp−0x7CE8=**表终点槽 0x9DC2C938**；
24B 行遍历 strncmp 前缀+strlen 精确双判；xori $s1,1/movz 唯一折叠返行指针。
v3 用的 0x9DC0CE38/0x9DC0CE3C 均非入口（中段/错映）=暖复位死点根因，已清零禁用。
表行布局 24B：name@0,maxargs@4,repeatable@8,cmd@12,usage@16,help@20。

### 三、eth 簇终审（0x9DC04454 起 8 函逐句；send/recv 旧记互换已正）

- dev* **双级寻址**：槽 0x9DC2C63C（gp−0x7FE4）→SB 锚→[SB−0x2D18]；链头 [SB−0x2D1C]。
- 分发偏移（签名铁证）：**init@0x20(dev,bd)｜send@0x24(dev,pkt,len)｜recv@0x28(dev)｜
  halt@0x2c(dev)**；state@0x1c（halt 后置 1）、next@0x30。
- v3 载荷 rx/tx 偏移按旧记互换=双向皆错，v4 已改；netglue_hook 同步
  （GP_BASE=0x9DC34620、imm 符号扩展、recv@0x28）。

### 四、LuCI "left-hand side expression is null" 定谳（host ucode 全链复现+验修）

**根因**：无 procd → 无 'system' ubus 对象 → `ubus.call('system','board')`=null →
`themes/bootstrap/header.ut:21` 的 `boardinfo.hostname` 抛 Reference error
（ucode 语义实证：null 成员访问即此错）。用 jow-/ucode 源构建宿主 ucode，以
实机同构作用域渲染全部 11 个 .ut 模板 **100% 复现**同一错误同一行。

**修复**（overlay 修补件压切片原件；assemble_image.py 增 overlay 优先规则）：
1. `themes/bootstrap/header.ut`：boardinfo 三处改 `boardinfo?.`（2×hostname+rootfs_type）。
2. `sysauth.ut`：上游笔误 `split(https_port,…)`→`https_ports`（listen_https 为串时崩）。
宿主 ucode 三场景（nullboard/https/normal）×全模板矩阵 **ALL RENDER OK**。
菜单→视图三点连线（menu.d→wixfbr131/{status,ubootkit,vendorweb}.js）闭合核验过。

### 五、载荷 v4 + v7.5 镜像（build_tag=v7.5-local-20261219）

- ubkk.bin **173808B** sha256=2230f3355675c12c2472b8e477f2d08dd4ed82789391924bde24df151b205f3b。
- 离线核验全绿：e_flags=0x50001005/e_entry；gp 捕获@idx13 早于首 jalr；vacall
  双槽+epilogue gp 纪律 39/39；旧错值六枚 bin 零残留；新值六枚全装载
  （find_cmd×3/printf×10/双槽各×1/SB 槽×8/gp×1）；capstone 双搜兼容。
- v7.5 镜像：squashfs 11051008B（used 11046987）1120 inodes；提取核验 22/22 全绿
  （uci-defaults×3、修补模板在片、无 /www/ubootkit、全 mode 644/755、六件 ELF R1、
  ubkk sha 对表）；**59/59 tests OK**（新增 v4 常量锁+LuCI 修补锁回归）。
- rootfs.bin=image[:11051008]（手工派生，sha256=15b6d9c1…）。

## 2026-12-19 failsafe Web 访问条件定谳（用户质询澄清，实证补记）

**它由谁提供**：failsafe Web = **ubkk.bin 载荷服务**（failsafe_beceem.c 写端 +
vendor_failsafe 模块 + vendor_net httpd/telnetd/dhcpd 移植）。厂商 U-Boot
（0xC00000-0xC40000 段）字符串实证 **0 个** failsafe/http/telnet/upload/webterm
命中（仅 DHCP client+sqload bootcmd）——**载荷不跑 = Web 不存在**。v3 死点后该
Web 至今从未存在过。

**全部触发条件**（缺一不可）：
1. U-Boot 控制台可达 = 开机 3s 窗口（env bootdelay=3；整片烧写会还原 bootdelay=0）。
2. 控制台手动加载：`sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000`（或
   `tftp 0x9E000000 ubkk.bin` + `go 0x9E000000`）。**ubkk.bin 必须是 v4**（v3 死点）。
3. 自测链全过 → net 就绪：httpd:80 / telnetd:23 / dhcpd，IP=env ipaddr（出厂
   192.168.15.2，serverip=192.168.15.254）。PC 接 LAN 同网段。
4. 浏览器 http://192.168.15.2 → 首页 "uBootKit U-Boot failsafe (M1)"。
5. 在线至 tcp_done/复位/断电。写门 PIN（1000+ticks%9000）在**串口**打印，
   `/unlock?pin=` 解锁后方可 POST /upload。

**写端（failsafe_beceem.c 实证）**：POST /upload key=uboot|firmware|jffs2|env
（fs0=firmware，hsqs 魔数检；jffs2=0x1985；env=VV-ENV-；uboot=0x0F/0x03）→
sf erase 整分区→sf write→分块回读校验→JSON；上传窗 0xBE600000（≤12MiB）、
回读 scratch 0x9E500000。备份=POST /backup（full|range）。重启=/reboot。

**一次性正确顺序**（此前"方案 A：v7.3 在跑→进 failsafe Web"为结构性错误，已废）：
前提（只读）`fw_printenv bootdelay`（或控制台 `printenv bootdelay`）；若 0 则用户
执行 `fw_setenv bootdelay 3`。
① PC：tftp 目录放 **ubkk.bin（v4）**+**U7-openwrt-rootfs.bin**，IP=192.168.15.254；
② 重启→3s 窗口进 `Beceem-5350 #`；
③ `tftp 0x9E000000 ubkk.bin`→`go 0x9E000000`→v4 自测日志→服务在线；
④ http://192.168.15.2 → /unlock?pin=<串口PIN> → /upload key=firmware 刷 rootfs
（PIN+hsqs 检+回读校验全在）→ /reboot → v7.5 根。
兜底（写端不可用才降级）：控制台 `tftp 0xBE600000 U7-openwrt-rootfs.bin` +
`sf erase 0x0 0xC00000` + `sf write 0xBE600000 0x0 0xA8A000`（无回读校验）。
编程器整片写后 bootdelay 回 0：须在 v7.5 根内 `fw_setenv bootdelay 3` 重建窗口。

## 2026-12-19 实机 v4 首跑判读与 v4.1 修正（真机日志定谳）

**实机战果（v4 自测链）**：printf/gp=0x9DC34620 ✓；cmdtbl 双槽真表（autoscr/go/
reset/unlzma/bootm/boot/bootd/iminfo 8 行真名）✓；find_cmd 真入口四字=
**0x3C1C0002 0x279C7A90 0x0339E021 0x27BDFFC8**（lui $gp,**2** 非 3——旧注释错字，
真机印证）；find_cmd("help"/"printenv") 真行指针 ✓；run_command("printenv")
全链通 rc=0（env 全量输出）✓；CP0 160MHz 精确 ✓。

**eth -1 根因（v4.1 已修）**：dev* = malloc 堆对象（实机 **0x9b0601d8**），旧校验窗
0x9DBF0000..0x9DE00000 只认码窗恒拒 → eth_getdev=0 → init/halt=-1 → net 未起。
修：dev* 窗改 RAM 窗 0x80000000..0xC0000000（SB/fn 仍码窗）；eth_init 传合成 bd_t
（驱动簇反汇编实证 $a1 全 MMIO/串参，无 bd 结构解引用）；vtable 印字恒用 devp 裸值。
RX 钩（netglue_hook）：帧形双序判定+原样转发已就绪，试运行自打印槽址。

**实机 env 定谳（IP 全纠正）**：ipaddr=**192.168.15.1**（设备=LuCI/failsafe Web 地址）、
serverip=**192.168.15.2**（tftp 服务器=PC）、gatewayip=192.168.15.254、
ethaddr=00:1D:88:1F:93:B9、bootdelay=5、ethact=Beceem ethernet。
分区（mtdparts 实证）：fs0 12288k@0｜uboot 256k@0xC00000｜jffs2 1280k@0xC40000｜
reserved0 1536k@0xD80000｜dsd 64k@0xF00000｜dsd1 64k@0xF10000｜env 256k@0xF80000｜
cs 64k@0xFF0000；Flash.1: fs1 12288k@0｜reserved1 4096k@0xC00000（第二片）。
写端四分区白名单（uboot/fs0/jffs2/env）与实机分区表吻合。

**LuCI 仍崩判读**：runtime.uc:133 die(ex) ← dispatcher.uc:960 = **sysauth 渲染链**
（theme_sysauth→fallback 'sysauth'）= 已定谳的 header.ut boardinfo 崩点——设备根
未刷 v7.5/7.6（修补件不在机）所致，非修复失效。v7.6 随片（内片 ubkk=v4.1）。

**v7.6 交付件**：U7-openwrt.bin sha=694f3cda…；rootfs.bin 11051008B sha=143ee38d…；
ubkk.bin v4.1 **173776B** sha=655ba09c2e8f89ec233aa5267b1adb50adea9807e02753a251f24d173cf90e3f。
61/61 tests（新增真机指纹锁+RAM 窗锁）。刷写（PC=192.168.15.2 起 tftp）：
`tftp 0xBE600000 U7-openwrt-rootfs.bin; sf probe 0 0 0; sf erase 0x0 0xC00000;
sf write 0xBE600000 0x0 $filesize`（$filesize 自适应防错长）→
`sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000` → Web http://192.168.15.1。

## 2026-12-19 run 2 判读：.bss 垃圾劫持定谳（v4.3 入口清 .bss）+ 看门狗解剖

**两轮不对称根因（objcopy 平铺 .bss 陷阱全案）**：平铺二进制 174928B 止于
__bss_start=0x9E02AC60——.bss（~24KB）**零字节不落盘=每次载入读历史 RAM 垃圾**。
run1 sqload 后垃圾≈0 → g_cap_on=0 → run_command 走 find_cmd 正道（printenv 全通）；
run2 tftp 后垃圾非零 → g_cap_on≠0 → run_command 被劫进 shell_exec → 崩/暖复位
→ bootcmd 续跑 = "跑完又进系统了"。**g_write_unlocked 垃圾非零=写门未解锁即放行
（安全漏洞）一并收口**。v4.3 修复：①linker.ld 边界符号+入口第一式纯汇编清
[__bss_start,__bss_end)（gp 捕获之前——捕获目标自身在 .bss）；②安全敏感静态全部
显式清零（g_cap_on/g_write_unlocked/g_pin/g_udp_handler/钩挂三态等）；③63/63 tests
（新增 .bss 纪律锁+安全静态锁）。

**看门狗全函反编译定谳（0x9dc112e0 wd_set）**：芯片判别 [0xAF000000]&~0xF==
0xBECE3520 → 控制=[0xAF000030] bit3（3540 变体 bit2）；重装=[0xAF8050F4]=秒×80e6；
上限 53s（env wd_timeout=0x35 即此）；**仅 sf 操作瞬时臂 6s/停**（sqload "start
watchdog: 6"/"stop watchdog" 同源）；无常驻踢狗。v4.3 载荷入口 ubkk_wdt_stop()
（=wd_set(0) 同式）停狗：防服务期 53s 复位打断 /upload 写流程；回 bootcmd 后
bootmngr 自行再臂。

**v7.8/载荷 v4.3**：ubkk.bin **175188B** sha256=69f238c46beb1a3d87ba56de773d780ead1b68fa67bb476de6f51f9baf517255；
rootfs 11051008B sha=77ee8023…；入口码序 prologue→清bss(sw$zero@idx22)→捕gp(idx28) 实证。

**v7.9**（LuCI 二弹：真机制复现定谳+全 null 点锁死）：
- 2026-12-19 实机回传：v7.7 rootfs（11051008B）烧入后 /cgi-bin/luci 仍同崩
  （dispatcher.uc:960→runtime.uc:133 "left-hand side expression is null"）。
- 真机制复现器（tools/luci-template-repro/）：真 ucode + 真 runtime.uc
  （proto 链/include 全机制）+设备真值桩（boardinfo=null、mediaurlbase=bootstrap）。
  **未补 themes/bootstrap/header.ut:21 复现设备同错**；overlay 补丁下 T1–T8 全绿
  （登录 root/错密、fallback、chrome blank=false、version=null 最坏、全 null）。
- 崩链定谳：登录渲染 include('header')→template/header.ut:7→themes/bootstrap/header.ut
  （boardinfo=null→line 21 `boardinfo.hostname` 抛→fallback 同抛→die@960）。**板件
  ubus 空=本机真值，凡模板对 null 取成员必抛**。
- v7.9 锁死点：themes/bootstrap/header.ut boardinfo?.×3（v7.5 起）+
  themes/bootstrap/footer.ut version?.×6（本轮新增，最坏情形 T7 实证）+
  template/sysauth.ut https_ports 兜底。附带：tools/luci-template-repro/ 留档。
- 产物：rootfs 11051008B sha256=e570e1c4746f1dd5…（v7.8=77ee8023…≠）；
  全镜像 16MB sha=987c750b…；ubkk v4.3 不变 175188B sha=69f238c4…。
- 核验：hsqs 魔数/header×2+rootfs_type/footer×6/sysauth×6/no-ubootkit/模板 644/
  全树无 777/boot 5 件/提取件本体过 T1–T8。
- 设备判别（先判后烧）：`grep -c 'boardinfo?' /usr/share/ucode/luci/template/themes/bootstrap/header.ut`
  =2 已带补丁（=0 则旧件需重烧）；`grep -c 'version?' .../themes/bootstrap/footer.ut` =6 v7.9。

**v7.10/载荷 v4.4**（LuCI 三弹：真凶=ubus null 首行，历轮同错文案≠同错位置之训）：
- 实机 v7.9（footer=3 行判定=已带补丁）仍同崩→“旧件”定谳作废。真凶链：
  **env.ubus=null（dispatcher `connect()` 失败静默返 null）→ 模板序言
  `ubus.call('system','board')` = null.call = “left-hand side expression is null”**。
  历轮 harness 桩里 ubus 恒为对象 → 从未走到 :11；崩点其实恒为 header.ut:11
  （boardinfo?. 修补从未触达真凶）。负对照：旧一行+ubus=null 复现 :11 同款错。
- 修复：themes/bootstrap/header.ut `ubus?.call`；dispatcher.uc 五处 session 点
  `ubus?.call`（登录提交优雅降级）；runtime.uc catch 真凶自报 die
  （--render-stack file:line 压进消息，任何残余 null 自报位置）。
- 总线真相钉（openwrt.rc）：ubusd socket 5s 轮询→`bus: ubusd up`/`BUS DEAD`
  +日志尾上串口；rpcd 存活判定→`RPCD DEAD`；`bus objects: N`（ubus list）。
  登录需总线（session=rpcd）；渲染不再依赖总线。
- 载荷 v4.4：服务环心跳（~54s 一报“service alive — Xmin left”；首包后零输出
  被误判卡死之教训——hook 首包打印本为一次性设计）；30min 窗不变。
- 产物：rootfs 11051008B sha=c431c42b1f39d38c…；ubkk 175492B
  sha=869c71252d38de01…；harness T1–T12 全绿（含 ubus=null 四场景）；63/63 tests。
