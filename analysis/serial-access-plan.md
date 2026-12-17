# 串口采集计划（只读、以不写 Flash 为前提）

## 静态固件能确认的串口线索

- U7/U9 的 `/etc/inittab` 只有 `::sysinit:/setup_np.msh`，默认配置没有 `getty`/交互式 shell。
- 两版 rootfs 还带有另一份 `/etc/inittab_shell`，内容为 `ttyS0::respawn:-/bin/ash`；但当前归档中的 `init_np`、`init_wp`、`setup_np.msh` 没有引用或切换到该文件的逻辑。因此它证明固件准备过一个 ttyS0 shell 配置，不证明设备默认会启用该 shell。
- `/init_np` 与 `/init_wp` 都读取 U-Boot 环境变量 `conshell`；`setup_np.msh` 在 `conshell=1` 时让部分用户进程输出留在控制台，在其他值时把这些进程的 stdout/stderr 重定向到 `/dev/null`。静态代码没有证明 `conshell=1` 会启用 getty，也没有证明如何安全地临时设置它。不要为测试而运行 `fw_setenv`、`saveenv` 或切换 factory/write_jffs2 环境值。
- `init_np`、`init_wp` 分别设置 `PS1` 为 `NP # `、`WP # `，说明固件按启动角色区分环境；但它们随后交给 BusyBox init，不能据此断定同一串口可同时访问两个 Linux 实例。
- 内核二进制含 `console=`、`earlycon`、`ttyS` 相关字符串，表明编译进控制台支持；它们本身不证明本机启动参数、UART 号/引脚或波特率。
- rootfs 的 `apps/RemoteProxy.cfg` 为一个软件接口记录 `/dev/ttyS0`、115200 baud；这是软件配置线索，不是板级 UART 引脚或 boot console baud 的独立确认。
- U7/U9 的 `/etc/inittab_shell` 都额外含 `ttyS0::respawn:-/bin/ash`，而归档中的默认 `/etc/inittab` 只有 `::sysinit:/setup_np.msh`，两个 init 脚本也未发现选择 `inittab_shell` 的逻辑。若把这行加入活动 `/etc/inittab`，BusyBox init 将直接 respawn `ash`，不是先启动 `getty`/`login`；因此应视为**无口令的 root 串口 shell**，不是安全认证入口。此前静态证据不足以解释默认 shell 的启动机制。
- 用户最初提供的终端片段为 `BusyBox v1.14.3 (2013-06-07 10:30:51 CST)`、`NP #`；执行 `?` 得到 `not found`，`help` 列出 ash built-ins。该完整 BusyBox build banner 与 U7 `/bin/busybox` 完全一致；U9 的日期为 2011-11-18。随后用户明确说明下面的详细运行记录来自助手构建的镜像。这证明该次启动已进入 U7 候选对应的 NP Linux/ash，而不是 U-Boot 提示符；但不单凭 `#` 提示符验证 UID 或登录认证机制。
- 用户提供的只读运行信息还包含 `console=ttyS0`、`boot_select=0`、`root=/dev/mtdblock0`、`init=/init_np`；当前 `/proc/mtd` 逻辑映射了 `fs0`、`uboot`、`jffs2`、`reserved0`、`dsd`、`dsd1`、`env`、`cs` 及 `fs1`、`reserved1`，dmesg 显示 Beceem SNOR Chip Select 0/1 两个 MTD 实例。当前输出摘要和各项证据边界见 [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md)。这解决了当次运行的 Linux 逻辑分区表和 console 参数，但没有独立核验 programmer 的芯片 ID、写入范围、每个文件到物理 Flash 的映射，或 U9 启动恢复路径。

## 安全采集顺序

### 1. 先被动抓取启动输出（但先排除启动写入风险）

1. **不要为了抓日志马上重启。** `setup_np.msh` 静态代码表明：仅当 `factory=1` 且 `write_jffs2=1` 时，NP 启动路径会执行 `/bin/mtd write`，将内置 Spanish/MXIC JFFS2 镜像写入由脚本动态选出的 `jffs2` MTD 标签。另在普通 NP 服务路径中，启动脚本会运行 `msg_center`；其 Wi-Fi enable handler 含 `/bin/wifi_eeprom load` 调用。若该 handler 被触发且 `WifiCalData` 不存在/为空，脚本会把 default E2P blob 写回名为 `WifiCalData` 的配置项。后端尚未确认，但这属于潜在持久化校准写入。仅确认 `factory`/`write_jffs2` 不足以证明启动完全无写入。若设备当前能提供 Linux shell，先只读核查 `fw_printenv factory write_jffs2`；`WifiCalData` 位于 `b64tool`/配置存储路径，当前没有验证过的无副作用存在性查询。若无法确认该项已有值且启动不会走写入分支，暂停受控重启。不要尝试修正环境值或 Wi-Fi 配置来配合采集。
2. 使用已有、已确认的板载串口接口/线序；只接共地和 TTL TX/RX，**不要把 USB-TTL 的 VCC 接到板上**。必须确认逻辑电平与引脚后再连线；不使用 RS-232 电平转接到 TTL 引脚，也不通过猜测针脚试接。
3. 若既有资料没有波特率，先用终端被动监听；115200 8N1 可作为候选值（来自 RemoteProxy 配置，但尚未确认是启动 console 参数），无流控。若乱码，仅尝试常见波特率扫描，不发送控制字符。
4. 只有确认下次启动不会走写入分支、且电源循环本身已获准时，才从上电前开始记录完整时间戳输出，覆盖 U-Boot、NP/WP kernel handoff、rootfs init 与服务启动；暂不按键打断启动。注明所接串口位置、波特率、设备状态，以及输出是否出现 `NP #`/`WP #` 或仅为日志。
5. 如果出现 U-Boot 倒数提示且用户已确认这是可恢复的本机控制台，可仅中断 autoboot 并执行下面列出的只读查询；否则保持被动捕获。

### 2. 若 U-Boot 接受命令，只运行只读命令

先输入 `help` 查看本机支持的命令，再按需运行：

```text
version
printenv
bdinfo
flinfo
```

仅在 `help` 中确实列出且命令文档/已有资料确认其为查询命令时才调用。重点保存 bootargs、console、NP/WP 选择、`mtdparts`、Flash ID、启动目标与 DRAM 报告。读取 `factory`、`write_jffs2` 后若发现两者都为 `1`，或任一值无法判定，则不要让启动继续进入 Linux 写入分支；不要改写环境变量。禁止 `saveenv`、`erase`、`protect`、`cp`、`mw`、`sf write`、`nand write`、`run` 未审阅的脚本，以及任何固件更新命令。若 `printenv` 显示网络密钥、密码或设备凭证，分享前应遮盖值，但保留变量名和非敏感 MTD/启动字段。

### 3. 若已有 Linux shell/授权维护 shell，只读采集

先采集最有助于平台判断的信息：

```sh
cat /proc/cmdline
cat /proc/mtd
cat /proc/cpuinfo
cat /proc/meminfo
cat /proc/iomem
cat /proc/interrupts
cat /proc/modules
cat /proc/mounts
cat /proc/net/dev
cat /proc/gemtek/boot_select 2>/dev/null
cat /proc/gemtek/boot_count 2>/dev/null
fw_printenv 2>/dev/null
```

再保存 `dmesg`（只读）与 `ifconfig -a`/`ip link` 输出。遇到文件不存在、权限受限或命令不支持时记录错误即可，不要通过 `insmod`、`rmmod`、`devmem`、写 proc/sys 节点或打开 `/dev/mtd*` 来“补查”。

分享前遮盖 Wi-Fi 密钥、密码、私钥/证书、设备序列号及可用于登录的令牌；保留 `/proc/mtd`、内存范围、IRQ、模块名、启动参数与错误文字。不要为收集信息读取/导出校准区或整片 Flash；如未来确需备份，须先确认器件、读出方式、数据敏感性和完整恢复方案。

## 离线启用 shell 与编程器写回的边界

从文件系统层面看，可以在**离线副本**中把 `/etc/inittab_shell` 的 tty 行合并到 `/etc/inittab`，或采用同等的 init 配置；这不是只改 `conshell`。但该行会直接启动无认证的 root `ash`，仅应用于隔离的实验设备/受控串口，并应有不启用它的回退镜像。当前仓库已生成 U7 与 U9 各自的离线串口 shell 候选镜像，并完成 SquashFS/文件树/字节边界检查；没有写入、启动或设备侧验证。产物及 SHA-256 见 [`../artifacts/serial-shell/README.md`](../artifacts/serial-shell/README.md)。

按用户补充，`U7.bin`/`U9.bin` 是用编程器从设备中读出的各 16 MiB 镜像，不是来源未知的下载升级包。**用户确认 U7 是主用、当前运行的固件，U9 是备用固件。**文件偏移 0 以 SquashFS `hsqs` 开始，各自文件系统都同时含 `/boot/uImageNP` 与 `/boot/uImageWP`。仓库仍未记录每次读出的芯片标识、起始地址/读出范围及编程器是否读取整颗 Flash；逻辑主/备用角色已由用户确认，但不能据此认定是两颗物理芯片或推导 A/B 分区与物理写入映射。若它们确为完整芯片读出，则 offset 0 的 SquashFS 结构是需要结合板级启动链解释的事实，并非可自行假设存在 U-Boot 前缀。现有编程器读出应视为重要原始证据并保留校验值；在确认每份文件对应的芯片 ID、读出地址范围/容量、是否完整覆盖、以及 `/proc/mtd`/U-Boot 分区映射和可验证恢复链之前，不得把修改后的 `.bin` 当作整片写入文件，也不能只因某份看起来较新就覆盖它。

离线候选镜像已按各自归档重建 SquashFS，并完成文件树、元数据、超级块和保留字节范围验证；U7/U9 原件均未修改。后续若用户自行进行任何硬件测试，仍须先确认候选文件应写入的目标芯片、分区/偏移和恢复方法，并做写前完整备份与写后读回核对。不要擦除 bootloader、calibration/E2P、JFFS2 配置或另一启动槽。助手没有连接 programmer、没有写入设备，也没有验证启动。

## 能解决哪些项目问题

| 采集项 | 能新增的证据 | 当前仍不能单独解决的事项 |
|---|---|---|
| U-Boot `printenv`/`bdinfo` | 当次启动变量、bootargs、启动角色、U-Boot 报告的 DRAM/Flash 初始化信息 | 芯片引脚连接、未导出的 U-Boot 内部逻辑、Flash 分区真实安全边界 |
| Linux `/proc/cmdline`、`/proc/mtd` | 运行时 MTD 标签/大小、console 参数、内核启动参数 | 不可把标签映射成用途；不提供未经核对的偏移/镜像安全性 |
| `dmesg`、`/proc/iomem`、`/proc/interrupts` | 实际初始化顺序、内核可见内存范围、IRQ 分配与驱动失败点 | 一个运行角色的输出不能自动代表另一 SoC/NP/WP 实例 |
| `/proc/modules`、网络状态 | 实际加载了哪些 NP/WP/iNIC/Beceem 模块，网卡接口是否注册 | 不证明模块功能正确或板级 MII/共享内存电气参数 |

## 对本项目特别重要的限制

用户提供的 PCB 信息现已记录为：BCS5350 与 RT3050F 各有自己的 RAM，RT3050F 没有 Flash。该信息有助于区分板上存储拓扑，但不能从单个 Linux `/proc/meminfo` 推出两颗 RAM 的容量/地址映射，也不能由此确认主 Flash 的连接对象、MTD 分区或恢复机制。串口读取到的 `/proc/mtd` 是运行时证据；分区用途与安全写入仍需其它证据交叉验证。

当前串口 shell 的最大不确定项是：默认 `/etc/inittab` 没有 getty，而 `inittab_shell` 尚未找到被启动脚本选择的证据。因此优先目标是**完整被动 boot transcript 和 U-Boot 只读信息**。不要把写持久环境变量、进入 factory 模式、启用 `write_jffs2` 或刷入修改后的 init 文件当作获得 shell 的方法。
