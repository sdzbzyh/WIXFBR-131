# RT3050F iNIC 用户态启动与配置路径

## 结论

U7/U9 的 `msg_center` 为同一 32-bit big-endian MIPS 可执行文件（127,764 字节，SHA-256 `33874ea83fa52f9786904f2552497368be9a69b7233b67aa66ce6f040c03dab5`）。对 `do_wifi_proc`、`do_wifi_conf_changed` 的静态 MIPS 反汇编和只读字符串地址解析见 [`wifi-startup-disassembly.txt`](wifi-startup-disassembly.txt)；生成脚本为 [`disassemble_wifi_startup.py`](disassemble_wifi_startup.py)。`msg_center`、驱动和工具均未执行。

这补上了此前还没还原的 iNIC 用户态发起端：NP 正常启动脚本启动 `/bin/msg_center`；该程序的 Wi-Fi 流程在 enable 路径中准备 AP profile、加载校准 EEPROM 内容，并检查/插入 `rt3052_iNIC.ko`。以下是从可执行文件中的固定字符串、函数引用及 rootfs shell 脚本得到的静态行为；它不证明指定设备当前一定进入了该分支。

## 已观察到的运行序列

1. **主系统启动管理程序**：`setup_np.msh` 的非 factory 路径调用 `start_process np`，启动 `/bin/msg_center`。`init_np`/`setup_np.msh` 读取 U-Boot 环境中的 `factory`、`conshell` 等变量。
2. **按 Wi-Fi 配置事件进入处理函数**：`msg_center` 的 `do_wifi_conf_changed` 有对 `do_wifi_proc` 的直接调用；`do_wifi_proc` 读取 `wifi_Mssid`、`wifi_Enable`，并在 enable 路径将 `ra0`/`ra1` 拉低后重新初始化。模块加载不是 `setup_np.msh` 里的直接 `insmod` 命令，而是 `msg_center` 里执行的字符串命令。
3. **生成 RT3052 AP profile**：`msg_center` 先执行 `mkdir -p /tmp/etc/Wireless/RT3052`，把 `Default` 写入 `/tmp/etc/Wireless/RT3052/iNIC_ap.dat`，再将 `/mnt/jffs2/conf/user/wifi.conf` 中去掉注释、去掉 `wifi_` 前缀的内容追加到该 profile。
4. **准备 EEPROM 数据**：随后执行 `/bin/wifi_eeprom load`。该脚本先用 `b64tool -g` 从名为 `WifiCalData` 的配置项取出 EEPROM 到 `/tmp/etc/Wireless/RT3052/iNIC_e2p.bin`；若输出文件不存在/为空，就复制 rootfs 的 `iNIC_e2p.bin_default`，再以 `b64tool ... -s` 将默认数据写回 `WifiCalData`。`/etc/Wireless/RT3052/iNIC_e2p.bin` 是指向该 `/tmp` 文件的符号链接。
5. **加载 iNIC 并同步 MAC**：`do_wifi_proc` 中可见 `lsmod | grep rt3052_iNIC` 检查；若未加载，执行 `insmod .../rt3052_iNIC.ko miimaster=bcmlan mac=$(hexdump -s 4 -n 6 ... iNIC_e2p.bin)`。这确认软件参数明确指定 Beceem `bcmlan` 为 MII master，并从 EEPROM blob 偏移 4 处读 6 字节作为模块 `mac` 参数。它仍不确认物理 MII/RMII 线序、电气模式或该 EEPROM 数据在板上的来源。
6. **启用接口并发布状态**：命令字符串随后 `ifconfig ra0 up`，在相应条件下也启用 `ra1`；通过 `iwconfig` 查询 ESSID/BSSID，并以 `cmscfg` 更新 `wifi_ready`、`wifi_BSSID`。
7. **依据设备 MAC 生成默认无线凭据**：`wifi_default.sh` 从 `cmscfg wmxaddr` 读取 MAC，再把默认 `wifi_SSID1..4`、`wifi_WPAPSK1..4` 中的 `%macNN%`/`%MACNN%` 占位符替换为该地址后写回 `cmscfg`。此脚本有持久化配置写入行为，不能作为只读诊断命令运行。

## 与 RT3050F 无 Flash 的 PCB 信息如何拼合

用户确认 RT3050F 没有 Flash、BCS5350 与 RT3050F 各有本地 RAM。固件 rootfs 本身包含 iNIC 模块、`iNIC.bin`/`iNIC_ap.bin`、default E2P blob 和 profile；`msg_center` 以 `miimaster=bcmlan` 加载模块，iNIC 驱动反汇编又显示 MII/in-band 与 RaCfg firmware/profile 上传 helper。整体证据支持“由 Beceem 主系统提供固件/配置，通过私有 MII/RaCfg 通道初始化 RT3050F iNIC”这一软件模型。

边界：反汇编尚未把 `iNIC.bin`、`iNIC_ap.bin`、profile 与各次 `SendRaCfgCommand` 的具体包字段逐项关联，也未确认实际板级线缆、时钟/速率、boot ROM 行为或 RT3050F 上电时从何处取首段代码。不能因为 RT3050F 无 Flash 就推断某个特定 MII waveform、芯片内部 RAM 容量或固件完整性校验方式。

## 持久化/校准数据安全

`wifi_eeprom load` 在缺少 `WifiCalData` 时不仅复制 default 到临时文件，还运行 `b64tool ... -s` 写回配置项；`wifi_eeprom save` 路径还调用 `iwpriv ra0 set SaveExtE2P=1`，脚本日志明确称会保存 EEPROM 到 Flash。当前不确认 `b64tool` 的物理后端、写入原子性或数据是否为设备唯一校准值，因此：

- 不要为了采集串口输出而重启设备或触发 Wi-Fi 配置变更，除非已确认 `WifiCalData` 已存在且有安全的数据备份/恢复计划。
- 不运行 `wifi_eeprom save`、`setmac`、`wifi_default.sh`、`wifi_eeprom load` 或 `iwpriv ... SaveExtE2P` 来“检查”状态。
- U7 当前运行时 `/proc/mtd` 将 `/dev/mtd5` 标为 `dsd1`，完成了该次 Linux 逻辑设备名对应；它与 Beceem Flash2.x DSD 内部 section/偏移的关系仍未完成映射。E2P、DSD、MTD 三者不能互相等同。

## 适配含义

iNIC 并非一个只需配置普通 `rt2800soc` 即可的附属无线芯片：现有固件依赖私有 MII master、RaCfg profile/firmware 上传、EEPROM 校准 blob 和 MAC 同步。若做 OpenWrt 主平台，必须保留或重写这条主机侧控制和数据路径；如果不能取得 RT3050F 的正式 firmware upload 接口说明，需要以 `rt3052_iNIC.ko`/`msg_center` 静态协议为参考逆向，而不能宣称 upstream Wi-Fi 驱动可直接接管。
