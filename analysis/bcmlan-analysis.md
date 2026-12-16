# BCS5350 `bcmlan` / AR8236 MII 主机侧静态分析

## 模块身份与角色

U7/U9 `bcmlan.ko` 字节相同：26,324 字节，SHA-256 `9a18a995893eada3318024d73333c3d86f07178efc087ca39344e3e6681cc99f`；MIPS32 大端、Linux 2.6.29.4 `MIPS32_R2`。逐函数反汇编见 [`bcmlan-disassembly.txt`](bcmlan-disassembly.txt)，生成脚本 [`disassemble_bcmlan.py`](disassemble_bcmlan.py)。没有加载模块。

NP 启动脚本通过 `/root/bcmlan.ko lanaddr=...` 加载主 LAN netdev；`msg_center` 随后以 `miimaster=bcmlan` 加载 RT3052 iNIC 模块。这个调用关系把两个侧连起来：**Beceem `bcmlan` 是 iNIC 驱动查找的 MII master netdev**，不是可随意替换成 `eth0` 的名称。驱动还使用私有 `shm_lock`、`register_shm_func_handler`、Beceem mirror 与 cache helper，因此它并非仅有一个标准 Linux MDIO bus。

模块参数元数据可见 `lanaddr`（char pointer）、`phynumber`（ulong）、`phypolltimeinms`（ulong）和 `hz_val`。这些参数说明初始化可配置 LAN 地址、PHY 索引和 PHY polling timing；静态模块参数默认值不能代替设备运行时值。

## 中断/轮询与 LAN 数据面

- `init_module` 创建并注册 Linux Ethernet netdev，设置 MAC、netdev operation、PHY/MDIO polling/interrupt 相关处理、tasklet，并连接 Beceem 共享内存函数。`intr_handler` 在相关中断状态成立时调度 LAN RX tasklet；tasklet 入口转到 `bcm_device_poll`。
- 初始化读取常量地址 `0xbef9038c` 的 LAN shared-memory signature，与 `0xafbf` 比较，并读取 `0xaf0067fc` 相关状态；代码分支区分 `Interrupt` 与 `Polling` 模式。`request_irq`、timer/polling API 和 tasklet 都出现在符号/调用路径中。**这些地址的物理意义、IRQ 编号/触发方式与“由哪颗 SoC 写入 signature”仍未知。**
- `bcm_recieve_handler` 消费 Beceem DMA/shared-memory 接收缓冲，调用 cache invalidation helper、`eth_type_trans`、LAN mirror helper 及 `netif_rx`。这确认主 SoC Ethernet RX 由 Beceem 私有 DMA/共享内存通路交给 Linux 网络栈。
- `isPktAvailInDMA` 从接收项状态字的高 nibble `0xb0` 做就绪检查。这里只是二进制可见的状态判断，不能据此独立定义完整 packet descriptor 结构。

## AR8236 的 MDIO 路径

`bcmlan.ko` 含 `ar8236_mii_read/write`、`ar8236_phy_setup`、`ar8236_phy_is_link_alive`，也含 `athrs26_mdio_read/write` 两套命名的 MDIO 操作。AR8236 helpers 直接访问 MIPS 固定地址 `0xaf002828` 至 `0xaf00283c` 一组寄存器；这更像 SoC/Beceem 私有 MDIO host controller 的寄存器窗口，而不是 AR8236 switch 本体的物理地址。`ar8236_phy_setup` 遍历固定步长配置项，按传入 PHY 索引写寄存器；link-alive 检查也通过上述控制器读状态。

静态证据因此支持：AR8236 的 PHY/MDIO 配置由 BCS5350 `bcmlan` 主机侧控制路径负责。它没有给出板上 MDIO 地址、外接 PHY 拓扑、CPU port、switch VLAN 表或 RGMII/MII pinmux。OpenWrt 侧或可复用 AR8216/AR8236 switch 层，但前提是先为 BCS5350 实现并验证 MDIO controller/bus 与真实拓扑；不能将固件中的 helper 直接等同于已确认的主线平台驱动。

## 与 RT3050F iNIC 的配合

`msg_center` 静态字符串显示 iNIC 参数为 `miimaster=bcmlan`，并从 `/etc/Wireless/RT3052/iNIC_e2p.bin` 的偏移 4 读 6 字节作为 iNIC MAC。该路径与 `inic-driver-analysis.md`、[`wifi-startup-analysis.md`](wifi-startup-analysis.md) 的 MII/RaCfg 模块收发/加载路径一致。因此用户提供的“RT3050F 无 Flash”并不妨碍软件层理解固件来源：相关 driver/firmware/profile/E2P blob 均存在 BCS 主系统 rootfs；仍未知实际 MII 引脚/时序、芯片内部 RAM 装载地址及 iNIC ROM 早期启动过程。

## OpenWrt 适配含义

这个模块将剩余主平台移植范围进一步具体化为：

1. 重建/替代 BCS5350 `bcmlan` 私有 MAC + DMA/SHM 收发、IRQ/polling、cache coherence、netdev/PHY notifier 接口；
2. 实现有资源描述的 BCS5350 MDIO controller，使标准 Linux PHY/switch 代码可以访问 AR8236；
3. 为 RT3050F iNIC 提供 `bcmlan` 等价 MII master 和兼容 RaCfg/E2P/MAC 启动流程，或在主线方案中完全替换 iNIC firmware transport。

没有 BCS5350 register map、IRQ/resource、共享内存区域映射、MII 电气/时序与可构建的主平台内核来源前，不能把这些代码安全地改写成可启动 OpenWrt target。不要用 `devmem` 验证固定地址，也不要加载旧模块测试。
