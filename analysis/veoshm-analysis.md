# Beceem VEoSHM NP/WP 虚拟以太网静态分析

## 范围和可复现性

对象为 U7/U9 rootfs 的 `veosm_np.ko` 与 `veosm_wp.ko`。复现脚本 [`disassemble_veoshm.py`](disassemble_veoshm.py) 对四个模块的 15 个关键函数进行 MIPS32 大端静态反汇编，结果见 [`veoshm-disassembly.txt`](veoshm-disassembly.txt)。模块未执行或加载。

- U7/U9 的 NP 模块 SHA-256 均为 `cef2f90a95872067581c7c8f2841fe741cba7656450fb88048dad126b6b0b0a2`；WP 模块 SHA-256 均为 `874ea7ccc59797020215b03b06f645cfdce10d29983878e65640ee0ad16285d3`。
- 15 个被选函数中 10 个在 NP/WP 之间也完全相同；5 个角色差异函数为 `WPveoshmintf_init`、`veoshm_init_net_device`、`Wimax_init_net_device`、`WP_Submit_RxSkb_ND`、`Veoshm_submit_GDMA`。U7 与 U9 同一角色的这些函数均相同。
- 导入 API 按角色分化：NP 特有 `bcm_memcpy_gdma`；WP 特有 `SendPacketToFW` 与 `Wimax_veoshm_xmit`。共有依赖包括 Linux netdev/skb/softirq/tasklet API、Beceem mirror/cache helper 等。

## 脚本给出的启动顺序

`setup_np.msh` 显示：NP 加载 `bcm_gdma.ko`，再加载 `veosm_np.ko`，配置 `veosm0` 为 `169.254.0.2`。WP 加载 `veosm_wp.ko`，将 `veosm0` 配为 `169.254.0.1`，再把默认路由指向 NP；WP 启动 NFS 服务，NP 等待后挂载 WP 的日志、临时共享目录和 JFFS2。两侧这些是固件脚本内的显式软件配置，不代表物理 RAM/总线地址。

结合用户提供的 PCB 观察，BCS5350 与 RT3050F 各有本地 RAM，RT3050F 无 Flash。这里的 Beceem `*_shm` 接口指向 NP/WP 间的厂商数据通路；**不能从模块名或软件接口断言两颗 SoC 共用同一颗 RAM**。它可能依赖专用映射/共享窗口或私有传输机制，但本次静态证据没有给出物理拓扑、两侧地址换算或完整协议。

## 数据路径中直接可见的行为

- `veoshm_start_xmit` 从网络设备发送入口，根据接口状态/角色调用 `NP_Submit_TxSkb_Shm` 或 `WP_Submit_TxSkb_Shm`；因此一个通用 netdev 入口分派到两种不同侧的提交实现。
- NP 提交路径填充共享描述符一组偏移（相对描述符地址可见 `0x0c`、`0x10`、`0x14`、`0x16`、`0x17`、`0x18`、`0x1c` 等字段），再进入 `Veoshm_submit_GDMA`。这里只记录代码中的偏移，不为未知成员强行命名/解释；NP helper 最终调用 `bcm_memcpy_gdma`，并提供 `NP_Callback_Handler` 完成回调。
- WP 的 `Veoshm_submit_GDMA` 改用 `memcpy` 加间接 callback 路径；WP 提交函数还调用 Beceem cache writeback/invalidate helper、`sip_mirror_pkt`，并操作共享描述符/状态。NP 与 WP 的复制/同步实现不同，不能替换成一个“地址相同、只要 memcpy”的通用接口。
- `NPveoshm_irq_handler` 会调度 tasklet；软中断 handler 读取描述符/队列并进入收包函数。`NP_Callback_Handler` / `WP_Submit_RxSkb_ND` 可见 skb 长度设置、`eth_type_trans`、mirror helper 与 `netif_rx`，形成从 Beceem 私有接收缓冲到 Linux 网络栈的交付路径。实际通知位/doorbell 与队列边界尚未完全定义。
- NP/WP 相关函数中出现 `platform_get_resource`、`request_irq`、`open_softirq` 等注册路径，也依赖 `cpu_data` 和 Beceem cache helper。IRQ number、resource 的生产者、softirq index 的角色和内存屏障要求需要结合完整平台初始化继续确认。
- `Wimax_init_net_device` 注册 `bcmeth`，代码中还访问 `0xbef9xxxx` 常量；这些是 ET_REL MIPS 代码里的地址常量，不足以认定物理地址、CPU 可见的别名或 RAM 大小。

## 对适配范围的结论

1. **这是一套 Beceem 双域私有 transport，不是标准 Linux DMAengine 或普通以太网桥的直接替代。** 需要重建描述符/队列、通知、中断、cache coherence、GDMA 复制与完成回调的语义。
2. **两颗 SoC 各有本地 RAM 的 PCB 信息改变的是物理假设，不消除共享数据面依赖。** 需厘清 NP/WP 是否通过窗口、mailbox、专用 GDMA 或其它共享机制交换 skb/buffer；现有驱动只能证明软件层有 `veoshm`/GDMA/cache 接口，不能证明实际物理方案。
3. rootfs 同时包含 RT3052 iNIC 模块和 `/etc/Wireless/RT3052/iNIC.bin` 等固件；`msg_center` 可执行文件中也有 `rt3052_iNIC` 模块路径字符串，但 setup shell 脚本没有直接 `insmod` 该模块，用户态触发/加载调用链仍未还原。由于用户确认 RT3050F 无本地 Flash，固件文件来自主系统 rootfs 是合理的软件存放路径；它实际如何送达 RT3050F，仍应按 [`inic-driver-analysis.md`](inic-driver-analysis.md) 中已确认的 MII/RaCfg 静态证据谨慎描述。
4. 当前可以基于代码做协议/结构体假设表、脚本启动序列和读写方向图；不能生成可工作的平台代码/DTS，因为真实 RAM carve-out、物理地址映射、IRQ/resource 与 cache 属性未确认。

## 后续只读证据优先级

若获准通过已有安全串口访问系统，优先获取 `/proc/cmdline`、`/proc/iomem`、`/proc/interrupts`、`/proc/meminfo`、`/proc/modules` 和 U-Boot 的 `bdinfo`/启动变量（按 [`serial-access-plan.md`](serial-access-plan.md) 的防写入条件执行）。这些信息可以约束各运行角色的内存与 IRQ 模型，但不能替代 SoC/板级地址资料。不要尝试 `devmem`、加载模块、改环境、读写 `/dev/mtd*` 或试刷。
