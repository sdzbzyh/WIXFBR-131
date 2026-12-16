# RT3052 iNIC 驱动与 MII/in-band 路径静态分析

## 范围与产物

只对 U7/U9 rootfs 中的 `rt3052_iNIC.ko` 做 ELF 符号、重定位、模块参数和 MIPS32 大端静态反汇编；没有加载模块、执行固件或与设备通信。可复现脚本为 [`disassemble_inic_driver.py`](disassemble_inic_driver.py)，所选函数的反汇编与逐条重定位注释见 [`inic-driver-disassembly.txt`](inic-driver-disassembly.txt)。

| 版本 | 大小 | SHA-256 |
|---|---:|---|
| U7 | 127,004 | `ca0cb237f6a2cd5efd116dc28d6bf4b70ee7adb702f02072995396cb1bf8b184` |
| U9 | 127,004 | `2f896318791f632a192e7724ee76a2058a353a0b747ea2b8fe2e3bf4b3698e52` |

模块整体字节并非完全相同，但关键的 18 个函数（固件/配置上传、初始化、MII 收发、桥接/in-band 处理及 MAC 同步路径）逐函数比较显示：指令字节和重定位目标均相同。4 个函数引用的字符串有所不同；差异为编译时 `__FILE__` 路径，例如 U7 的 `/home/daniel_juang/BCS5350/Clearwire-new/.../rt_mii_dev.c` 与 U9 的 `/home/daniel/Beceem/Clearwire/.../rt_mii_dev.c`，不属于运行时总线协议差异。未对未选取的全部函数作等价结论。

## 驱动明确声明的接口/参数

`.modinfo` 将其描述为 `Ralink iNIC 802.11n WLAN MII driver`，作者字段是 Ralink 的 XiKun Wu。参数说明包括：

- `miimaster`：MII master 网络设备名；初始化代码通过 `dev_get_by_name()` 查找该设备。
- `syncmiimac`：与 MII master 同步 MAC。
- `mode`：AP（描述为默认值）或 STA；`mac` 可提供 iNIC MAC 地址。
- `bridge`：开/关 iNIC 内置 bridge engine；`csumoff` 控制 IPv4 TCP/UDP checksum offload。
- `root`：模块元数据原文注释为 “firmware and profile path offset”；`max_fw_upload` 注释为 “Max Firmware upload attempt”。

参数名称和说明来自模块元数据；不据此推断实际启动时的参数取值或 RT3050F 管脚连线。

## MII 数据与控制路径（从函数/重定位可见）

1. `rlk_inic_init` 以 `miimaster` 查找 master netdev，分配并注册 iNIC 的 Ethernet netdev，调用 `RaCfgInit`，并建立驱动自己的 `mii_open`、`mii_close`、`mii_send_packet`/MII transmit callbacks。固件中可见 `ra` + 序号的接口命名格式。
2. `rlk_inic_mii_xmit` 最终调用 Linux `dev_queue_xmit` 将 skb 送往 MII master；若开启 `syncmiimac`，它会对 MII 路径中的相关 MAC 位作同步处理。该二进制没有描述实际 RMII/MII 时钟、总线位宽、电气模式或连接器 pinout。
3. `mii_send_packet` 会检查/丢弃远端 in-band 控制帧，并在某些数据帧路径调用 `Insert_Vlan_Tag` 后经 MII master 发送；EAPOL (`0x888e`) 有单独处理分支。桥接代码 `my_br_handle_frame` 检查 VLAN/特殊协议，剥除/整理相应 skb 后将管理帧交给 `racfg_frame_handle`。
4. `in_band_rcv` 明确检查 skb protocol `0xffff`，并送入 Ralink 配置帧处理；`racfg_inband_hook_init` 引用 `br_handle_frame_hook` 并注册 packet handler。管理/固件控制与普通 Wi-Fi Ethernet 数据因此共享 MII/in-band 路径，而非一个可以直接视为独立标准 802.11 网卡的简单接口。
5. 这些代码依赖旧网络栈 API（包括 bridge hook、netdev notifier、旧 credential/profile 访问等）。现代内核上不能通过改 `vermagic` 或只改 Kbuild 复用该 `.ko`；要么取得并审查对应可许可源码后移植，要么按协议重写 MII host/netdev 适配和 in-band control handling。

以上是函数控制流的静态解释；具体字节格式、VLAN ID、私有命令号与主 SoC 端转发规则还需要更完整字段追踪/平台源代码，不在此推定。

## 固件/profile 上传链路

`RaCfgOpenAction` 的重定位字符串引用：

- `/etc/Wireless/RT3052/iNIC_ap.bin`、`iNIC_ap.dat`；
- `/etc/Wireless/RT3052/iNIC_sta.bin`、`iNIC_sta.dat`；
- `/etc/Wireless/RT3052/iNIC_e2p.bin`。

归档中确认存在 `iNIC.bin`、`iNIC_ap.bin` 和 `iNIC_e2p.bin_default`；列出的 STA 文件名来自驱动代码字符串，不代表该文件实际包含在这两个 rootfs 中。`_upload_firmware`、`_upload_profile` 和 `RaCfgUploadAction`/`RaCfgInitCfgAction` 使用 CRC 相关 helper、`SendRaCfgCommand`、timer/响应处理函数；模块参数中有 `max_fw_upload`。这支持“通过专有 RaCfg in-band 控制交换上传固件/profile”的路径判断，但本轮没有把全部包字段/校验算法反编译到协议规格。

## 对适配的结论

- RT3050F 应作为 BCS5350 主 SoC 旁的附属 iNIC 子系统处理；`miimaster` 说明软件上需由一个已命名的主网络设备承载 MII skb 流量，但不揭示具体 PHY/RMII/MII 走线。
- 主线 `rt2800soc` 等普通 Ralink Wi-Fi 驱动不能仅凭文件名或 SoC 型号认定可替代本专有 iNIC/MII/RaCfg 架构。必须优先保留或重写固件下载、profile/E2P、MAC 同步、bridge hook 和 management frame 路径。
- 由于现有仓库只有旧 2.6.29.4 二进制模块及固件、没有对应 iNIC 源码/构建树，本轮能建立静态协议边界和移植接口清单，不能生成经过验证的可替代内核驱动。
- 此模块结论不改变整机 target：主线 OpenWrt 平台仍需先为 BCS5350 主 SoC 建立启动、CPU/内存、中断、时钟和 Flash 基础；RT3050F 支持是之后的子系统工作。

## 复现

```sh
python3 -m pip install -r analysis/requirements-analysis.txt
python3 analysis/disassemble_inic_driver.py
```
