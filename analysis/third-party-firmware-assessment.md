# CLEAR Hub Express (WIXFBR-131) 第三方固件适配评估

## 结论先行

**目前没有找到可确认直接刷入 WIXFBR-131 的第三方预编译固件。** 最接近的公开代码参考是旧的 OpenWrt 衍生仓库 [`jhbsz/LC4`](https://github.com/jhbsz/LC4)，但现有证据显示它提供的是 Beceem WiMAX **USB dongle** 软件包，而不是 CLEAR Hub Express 的板级支持。不能把该仓库构建出的镜像直接刷入这台设备。

短期最现实的路径是以当前 U7/U9 原厂固件为基线，做受控的用户空间修改；如果目标一定是换 OpenWrt，则需先做板级移植项目，而不是套用一个现成 target/image。

## 设备识别（来自本仓库镜像）

- `www/FCC_Statement.pdf` 的页面文本写明：`CLEAR Hub Express (WIXFBR-131 WiMAX/WiFi RSU)`；同一声明写有 2.5–2.7 GHz、5/10 MHz 带宽。
- 根文件系统的 `/etc/issue` 显示 `Linux on Alta`；启动日志显示 U-Boot 1.3.4、MIPS 4KEc、128 MiB DRAM、16 MiB Flash、Linux 2.6.29.4。
- 两份根文件系统都含 `/boot/macxvi350.bin`、WP/NP 双内核和 Beceem/WiMAX 用户空间组件；`macxvi350.bin` 在 U7/U9 中完全相同。
- 一个社区设备资料条目把 WIXFBR-131 标作 Gemtek，并称 CPU 为 BCS5200、Wi-Fi 为 RT3070L；该条目未给出硬件版本或实测记录，因此**只作待验证线索，不作为兼容性结论**。

## 检查到的候选

### OpenWrt 衍生仓库 `jhbsz/LC4`：可参考，不可直接刷

仓库：<https://github.com/jhbsz/LC4>（GPL-2.0，最近可见提交在 2019 年）。它包含：

- `package/beceemwimax/Makefile`，包描述明确是 **“Beceem WiMAX USB dangle driver”**；打包的是 Beceem 用户态程序、证书、配置和 `macxvi200.bin`。
- `package/beceemcscm/Makefile`，用于 Beceem CSCM/EAP 用户态软件。
- `target/linux/generic-2.6/patches-2.6.26/` 下有 Beceem/drxvi314 相关内核补丁。
- 仓库目标列表中没有 `WIXFBR-131` / CLEAR Hub Express 专用 target；这些 Beceem 包是通用 USB modem 路径，不证明支持设备内置的 WiMAX 子系统。

与本设备的关键差异：

1. 本设备固件有 `macxvi350.bin`；候选包安装 `macxvi200.bin`。这两者不能因为名称相似就互换。
2. 候选包面向 USB dongle；本设备启动日志是从根文件系统加载板载 `/boot/macxvi350.bin` 到 `0xBFC00000`，并启动独立 WiMAX processor。
3. 候选代码的相关内核补丁目录为 Linux 2.6.26；设备运行 2.6.29.4，而且还依赖原厂 `drxvi314_*`、`veosm_*` 等模块。内核 ABI、板级总线和二进制模块均未证明兼容。
4. 即使能用该源码构建 MIPS 用户态，也缺少本板的 flash/MTD 布局、GPIO/LED、无线校准、升级包头/校验和恢复流程。

因此它是**研究 Beceem 软件栈和 OpenWrt 打包方式的参考资料**，不是推荐刷入的固件。

### WIXFBR-117 / WIXFBR-131 社区资料：不足以证明共用固件

检索到的社区设备条目声称 WIXFBR-117 与 WIXFBR-131 属相近系列，但资料标注为未测试/驱动待做，没有可用固件或板级代码。即使共享芯片，也仍可能存在不同的 WiMAX RF 校准、Flash map、无线前端和 bootloader 数据；不能据此刷入 WIXFBR-117 固件。

## 推荐方案

| 路径 | 适配判断 | 建议 |
|---|---|---|
| 直接刷公开的 OpenWrt/LC4 镜像 | **不建议 / 未证明兼容** | 不要试刷；没有 WIXFBR-131 target，也没有完整板级支持证据 |
| 基于 U7/U9 做轻量用户空间修改 | **最可行** | 尽量保留原内核、内核模块、`macxvi350.bin` 和校准配置；先验证升级器和镜像尺寸/校验规则 |
| 把 LC4/OpenWrt 移植到本机 | **理论可做，投入较大** | 需要精确硬件 revision、内核源码/config、MIPS 工具链、驱动源码/许可、MTD layout、串口恢复方案；专有 WiMAX blob 仍需保留 |

## 在考虑刷写前必须确认

1. 机身标签的硬件版本、FCC ID、PCB revision，与固件网页上的 PID/MID/HID 是否一致。
2. U-Boot 的完整环境变量、MTD 分区表、`fwupgrade` 对升级包的验证/写入逻辑以及 boot fallback。
3. 内核配置、设备树/板级代码（该年代 MIPS 设备通常使用 board file）、所有 `.ko` 的 ELF 架构与依赖。
4. WiMAX/射频校准数据是否设备唯一，以及能否从独立分区完整备份还原。
5. 可用的串口/JTAG 或可靠的救砖路径；没有这些不应写入任何实验镜像。

## 来源与证据强度

- 强证据：本仓库的 FCC 声明、原始 U7/U9、内核启动日志、通过 CRC 验证的 U-Boot images、Actions 中 `unsquashfs` 的成功解包记录。
- 公开代码参考：[`jhbsz/LC4`](https://github.com/jhbsz/LC4)，尤其是 [`package/beceemwimax/Makefile`](https://github.com/jhbsz/LC4/blob/6cdd53f2c112c47485fe4ad73feec91b789e09f5/package/beceemwimax/Makefile) 与 [`package/beceemcscm/Makefile`](https://github.com/jhbsz/LC4/blob/6cdd53f2c112c47485fe4ad73feec91b789e09f5/package/beceemcscm/Makefile)。
- 弱证据：社区设备资料中的 Gemtek/BCS5200/RT3070L/WIXFBR-117 关系；需由 PCB、芯片丝印或原厂资料确认。
