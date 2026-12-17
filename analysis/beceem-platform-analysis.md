# BCS5350 GDMA 与共享内存接口静态分析

## 本轮对象

U7/U9 rootfs 内包含 Beceem `bcm_gdma.ko` 和 `veosm_{np,wp}.ko`。本轮对 U7/U9 `bcm_gdma.ko` 作了 ELF 符号/重定位和关键函数的 MIPS32 大端静态反汇编，未执行或加载模块。复现脚本 [`disassemble_beceem_gdma.py`](disassemble_beceem_gdma.py)，函数级输出 [`beceem-gdma-disassembly.txt`](beceem-gdma-disassembly.txt)。

| 模块 | U7 大小 / SHA-256 | U9 大小 / SHA-256 | 已确认信息 |
|---|---|---|---|
| `bcm_gdma.ko` | 14,112 / `5dc10c297af9535b983c11072e4f328c9ebc57eb2a6653a3583daef196b73f14` | 14,096 / `25596a7656fd5cf8e38398d9f863e9dcc369f988d1480a13ad0d88739c8b679d` | ELF `.modinfo` 标为 `GPL`、`Beceem GDMA Controller Driver`；17 个关键函数代码字节一致，2 个 power-save callback 只见 build source path 字符串差异。 |
| `veosm_np.ko` | 29,520 / `cef2f90a95872067581c7c8f2841fe741cba7656450fb88048dad126b6b0b0a2` | 相同 | 模块描述为 `BCS5350 virtual ethernet over shm driver`。 |
| `veosm_wp.ko` | 29,708 / `874ea7ccc59797020215b03b06f645cfdce10d29983878e65640ee0ad16285d3` | 相同 | 同属 NP/WP 共享内存虚拟以太网模块族。 |

## GDMA 中直接可观察的硬件/内存耦合

- `gdma_init` 在初始化路径读取由指令构造的地址 `0xaf0067fc`；若读取非零，会记录 `SORRY, GDMA IS NOT SUPPORTED ON WP...`。这明确表明厂商代码对 WP 角色有特殊限制。该值是二进制中的 MIPS 地址常量；其物理地址映射、寄存器含义与访问时序仍未由原理图或 SoC 文档确认。
- `is_space_avail_in_cmd_fifo` 与 `free_space_avail_in_cmd_fifo` 都读取 `0xaf00c810`，再按位判断/提取 FIFO 状态。代码使用直接地址常量，不从标准 platform resource/DT API 获取资源。
- `get_shm_id`、`init_shm_id`、`incr_shm_id` 对 `0xbef8de40` 作读取、清零和递增；GDMA callbacks 还访问 `0xbef9xxxx` 一组固定地址。报告只记录 binary-level 地址，不据此断言其是物理 RAM、寄存器、缓存别名或准确内存区域边界。
- `get_gdma_desc` 对输入 ID 按 `0x12c` 取余，并以 32-byte stride 从 `pgdma_adapter` 管理的基址选取 descriptor。此为函数算术行为，不足以单独定义 descriptor 结构/队列完整协议。
- `submit_to_dma_fifo` 及 `bcm_memcpy_gdma` 使用 `shm_lock`/`shm_unlock`、`WrapperOfCacheHitInvalidate`、`bbAsicCacheHitWriteBackInvalidate`，并构造/提交 GDMA descriptor；`bcm_memcpy_gdma` 还包含普通 `memcpy` fallback。由此可确认 GDMA 与共享内存锁、cache coherency 及 Beceem 自有 adapter 结构紧密耦合。

## 初始化、中断和调用接口

`bcm_gdma.ko` 声明/使用 `request_irq`、`free_irq`、tasklet、`register_shm_func_handler`/`unregister_shm_func_handler`、`RegisterPowerSaveCallbackFunc`；它导出的符号表至少包含 `bcm_memcpy_gdma` 与 `bcm_irq_cnxt`。`gdma_intr_handler`/`bcm_irq_cnxt` 经 tasklet/descriptor processor 处理队列。该 ABI 不是单纯标准 Linux DMAengine client interface。

`veosm` 的符号导入进一步连接 `bcm_memcpy_gdma`、`bcm_irq_cnxt`、`bcm_do_mirror_for_veosm`、`bcm_do_mirror_for_wimax`、`register_shm_func_handler`、`shm_lock`/`shm_unlock` 和 Linux `netif_rx` 等网络路径。结合固件的 NP/WP 启动脚本，可确认共享内存虚拟 Ethernet 在厂商架构中承载跨角色数据面；其 ring/doorbell/中断协议、缓存一致性约束和真实物理映射仍未还原。

## WiMAX NP/WP 私有驱动：固件下载与 DSD/NVM

对 U7/U9 的 `drxvi314_{np,wp}.ko` 另选 17 个关键函数进行函数级静态比较，复现脚本 [`disassemble_beceem_wimax.py`](disassemble_beceem_wimax.py)，反汇编/比较结果见 [`beceem-wimax-disassembly.txt`](beceem-wimax-disassembly.txt)。四个模块的整体哈希各不相同，但所选 17 个函数的指令字节、重定位目标及引用字符串全部一致。未加载或执行模块。

- 初始化路径 `InitCardAndDownloadFirmware` 调用 target 参数解析、NVM 初始化和网卡注册；条件分支还会调用 `PropagateCalParamsFromFlashToMemory`。函数并不能据此证明 NP/WP 的完整启动先后或校准内容含义。
- `open_firmware_file` 通过内核文件接口打开调用方传入的路径；`BcmFileDownload` 记录路径、文件长度与目标地址，并包含下载和读回检查分支。驱动静态字符串含 `/lib/firmware/macxvi.cfg`。rootfs 中此路径是指向 `/mnt/jffs2/conf/app/macxvi.cfg` 的符号链接；该配置为 144 字节二进制，文件名、blob 与配置的具体映射尚未从本次代码确认。不能把它当成文本配置或把它等同于 `macxvi350.bin`。
- `bcm_ioctl_cfg_download` 接受经 ioctl 传入的固件/config 数据，检查结构长度和设备状态，再分配/复制缓存；遇到 Flexi-Config/ACP 分支时调用 `capture_and_merge_acp`，之后解析 target struct。即下载接口包含配置处理和结构解析，不只是把任意文件写入某固定地址。
- 模块的 NVM API 依赖外部 `bcmflash_raw_read`、`bcmflash_raw_write`、`bcmflash_raw_writenoerase`，并使用 Beceem 私有 Flash/NVM abstraction。它还导入 cache-maintenance helper、`register_shm_func`、GDMA/SHM 相关接口；因此不能把它当作独立的通用 WiMAX PCI/USB 驱动移植。
- 驱动有 Flash2.x control-structure 与 DSD 处理：字符串及 `BcmGetFlashCSInfo`、`ReadDSDHeader`、`ReadDSDSignature`、`BcmGetActiveDSD` 函数可见 Flash layout version、总容量/sector size、base address、DSD start/end 与 DSD1/DSD2 区间等运行时字段；DSD header 记录 magic、size、CRC、priority，active DSD 由优先级逻辑选择。`ValidateDSDParamsChecksum` 通过 NVM read 比较参数区 checksum。
- 这些是驱动理解内部 Flash/DSD 结构的证据，不是完整物理布局。用户提供的当前 U7 Linux `/proc/mtd` 将 mtd5 标为 `dsd1`，因此可确认该次运行中的逻辑设备名对应；但仍没有从 Beceem 私有字段中还原 Flash2.x section 与 Linux DSD 分区的精确偏移/大小，也没有找到可安全使用的 raw Flash 写入范围。模块包含 raw Flash 写、sector erase、DSD priority 更新等能力，因此校准/Flash 区域必须视为高风险、设备关键数据。
- `doPowerAutoCorrection` 的反汇编是若干状态位与 PMU/寄存器字段读改写逻辑；没有证据证明它就是 WiMAX PA 功率校准算法，也不提供 `MGFS39E2527A-01` 的 PA1/PA2 映射或物理单位。

## 对 BCS5350 平台移植的实际含义

1. **不能从目前材料安全地产生可工作的 SoC DTS 或 driver。** 固定地址和若干 descriptor/FIFO 算术已知，但缺少 register map、物理到 MIPS virtual mapping、IRQ number/trigger、DMA address width、clock/reset、memory region 与 cache policy。
2. 主线化至少需要实现/替代 BCS5350 GDMA 与 NP/WP shared-memory service：建立可审查的资源映射，定义 descriptor/ring、同步和中断模型，替换私有 cache API/shm lock，并让 `veosm` 等网络角色使用正式接口。
3. 移植闭源 WiMAX `drxvi314_*` 并非先决条件即可绕过主平台 bring-up；即使暂不支持 WiMAX，仍要决定 WP/NP 双域是否保留，以及系统能否在缺少私有共享内存接口时单侧启动。
4. 当前 checkout 保存的是固件与静态分析，不含 BCS5350 kernel source/config、MIPS target build tree 或可验证板级寄存器资料。因此目前能够落地的是兼容性边界、固定地址事实与 API 清单；写真实 platform driver/board file/DTS 会超出证据并有误操作风险，不能伪造完成状态。

## 边界

用户提供的串口输出已是当前全部内容；没有要求补采。此分析不推断 Flash 分区布局、固定地址的物理意义、板级连线或可刷写镜像格式。所有模块均保持未执行/未加载状态。
