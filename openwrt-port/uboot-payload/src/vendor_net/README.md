# vendor_net — uBootKit 网络栈逐字移植层

来源（全部**逐字拷贝、零修改**，改动只在 compat/ 与 netglue*.c 侧）：

| 文件 | 出处 |
|---|---|
| tcp.c | sdzbzyh/uboot-qsdk12.5-build `u-boot-2016/net/tcp.c`（与 vendor/ubootkit-uboot 导出逐字一致） |
| httpd.c / telnetd.c / dhcpd.c | 同仓 `u-boot-2016/net/`（= vendor/ubootkit-uboot/net/ 导出） |
| tcp.h / arp.h / arp.c | 同仓 `u-boot-2016/net/`（导出树缺的**内部头**+ARP 实现，补齐） |
| *.h（httpd/telnetd/dhcpd） | 同仓 `u-boot-2016/include/net/`（= vendor/ubootkit-uboot/include/net/ 导出） |

API 兼容层：`../compat/`（common/net/command/console/malloc/errno/capture/version/
ipq_api/div64/linux/{list,sizes}/failsafe）+ `../netglue.c`（libc/printf/capture/CP0 计时/
堆/find_cmd 派发/net 核心）+ `../netglue_hook.c`（NetReceive gp-slot 旋绕，槽址待 RE）。

真值参考：`vendor/mtk-ref/real_*.h|c`（api.github.com 单文件拉取的 u-boot-2016 原件快照）。
