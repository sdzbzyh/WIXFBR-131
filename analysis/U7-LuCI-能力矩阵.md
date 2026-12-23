# U7 LuCI 页面能力矩阵（用户态叠加阶段）

**用途：** 决定现有 LuCI 哪些页面可保留、哪些需要 U7 adapter、哪些应隐藏。基线是 U7 厂商 Linux 2.6.29.4/NP-WP 加 v7.22 用户态叠加，不是标准 OpenWrt target。页面存在、菜单可见、HTTP 能返回都不等于其后端可用。

## 结论

目前应保留三个 WIXFBR-131 自定义菜单：**只读设备状态、uBootKit 维护说明、厂商 Web 入口**。LuCI 登录/会话与 uhttpd/rpcd 在用户 v7.22 日志中有实机启动证据；设备状态视图可用 `rpcd file.read` 读 `/proc`。上游 LuCI slice 自带网络、无线、Firewall、Status、System、Software 菜单和视图，但这些视图调用的是一般 OpenWrt 的 `system`、`network.*`、`luci-rpc`、`iwinfo`、`hostapd.*`、`rc`、`firewall` 等对象/数据契约。它们不因菜单被打包而自动适配 U7 vendor manager。

在完成相应 U7 adapter 和硬件验收以前，建议将下表标为“暂不支持”的**写操作菜单隐藏**；无安全只读数据源的页面也隐藏，不要让标准 `netifd`、procd、fw3 接管 U7 的 `br0`/`bcmlan`/`ra0`/`bcmeth`/`veosm0`。隐藏/访问控制应在 LuCI menu/ACL 层和后端一起落实，不能仅靠 JS 不显示按钮。

## 自定义 WIXFBR-131 菜单

| 菜单/视图 | 当前实现与后端 | 阶段结论 |
|---|---|---|
| 设备信息 `admin/status/wixfbr131` | `status.js` 调 `file.read(path)` 读 `/proc/sys/kernel/hostname`、`/proc/version`、`/proc/uptime`、`/proc/meminfo`、`/proc/mtd`；`rpcd` file ACL 需核对仅授权这些只读路径。页面没有调用不存在的 `/cgi-bin/ubk/*` 或 `system.board/info`。 | **保留（只读）**。对 MemAvailable 做 fallback；MTD 仅展示名称/容量，不生成擦写按钮。现场再核路径权限与输出。 |
| uBootKit 维护 `admin/services/ubootkit` | `ubootkit.js` 是说明页，不调 ubus，不触碰 Flash；提醒使用 U-Boot 侧流程，载荷需先被启动。 | **保留（说明）**。文字不得暗示每次启动都有 failsafe，也不得把 Linux 维护页说成已验证的硬件写入功能。 |
| 厂商 Web `admin/services/vendorweb` | 视图链接到当前默认地址 `http://192.168.15.1:8080/index.asp`。依赖地址与接口实际配置。 | **保留但地址待现场核对**；可提示用户当前路由器地址不同时手动访问。 |

## 上游 LuCI slice 的通用菜单

上游切片 manifest 包含 `luci-mod-network`、`luci-mod-status`、`luci-mod-system`、`luci-app-firewall`、`luci-app-package-manager` 的 menu JSON/view。下表按视图源代码中的 RPC 契约归类；**unsupported 是本项目当前没有适配/验收，不是断言对应 vendor 服务绝不存在**。

| 菜单族 / 典型页面 | 上游依赖（视图源码/菜单条件） | U7 判断 | 建议 |
|---|---|---|---|
| Status Overview / 实时状态 | `system.board`、`system.info`、`luci.getRealtimeStats`、`luci-rpc.getNetworkDevices/getHostHints/getDHCPLeases`、`network.interface.dump` | vendor `system`/netifd 全部没有作为本项目标准服务移植；v7.22日志的“bus objects=6”未证明这些对象存在。 | **替换/隐藏**：入口由自定义设备信息页承担；后续如需 Overview，调用 U7 只读 adapter。 |
| Status Routes、Connections、Bandwidth、Wireless | `network.interface.dump`、`network.rrdns.lookup`、`luci.getConntrackList/getRealtimeStats`、`iwinfo.*`、host hints | 数据来自 netifd/iwinfo/conntrack，厂商接口由 vendor 脚本/私有驱动管理。 | **暂隐藏**；待只读 adapter 分别映射接口和计数器后再开放。 |
| Status System Log / Kernel Log / Processes | `file.read`/log service 或 `luci.getProcessList`；实际视图需逐个检查 rpcd ACL 和 file path | 有潜在低风险只读用途，但未做现场功能与 ACL 全面验证。 | 先保持隐藏或只保留经白名单的自定义只读日志页；不得宽泛授权 `file.exec`。 |
| Network Interfaces / Routes / DHCP / DNS | `network.interface.*`、`network.device.status`、`luci-rpc`、UCI network/dhcp、dnsmasq/odhcpd | U7 没有 netifd；现有 `/etc/config/network` 注释明示 advisory，不能驱动厂商网络。用户日志中的 `upnpd bcmeth no IP` 也不能确定管理 LAN 故障。 | **写操作隐藏**。先只读勘测 `ifconfig -a`、`route -n`、接口配置；如适配，专用 RPC 调 vendor 接口，做变更前备份/回滚。 |
| Network Wireless | `uci wireless`、`iwinfo.*`、`hostapd.<ifname>` 的 WPS 调用 | RT3050F 附属 iNIC 与 vendor RaCfg/MII 配套，不等同 mac80211/hostapd 设备；U7 根本没有通用无线 UCI target。 | **隐藏写操作**。若要实现，先盘清 RaCfg 命令、无线状态/校准只读链；绝不调用通用 hostapd/netifd 重配。 |
| Network Switch | `luci.getSwconfigFeatures/getSwconfigPortState`、`/sbin/swconfig`、UCI switch section | AR8236 由厂商初始化/私有拓扑控制；是否有可用 swconfig 实际后端尚未确认。 | **隐藏**，先只读确定端口映射和驱动；不得用 swconfig 写交换芯片。 |
| Firewall / NAT / Traffic Rules | `firewall` UCI、`fw3`、iptables、rpcd ACL；部分 status 另查 nft/iptables | 厂商已有 firewall / ip_passthrough 及网络启动顺序，不能推定 fw3 或 nft 与之兼容。重复接管可能断管理连接或破坏 WiMAX/bridge。 | **隐藏全部配置入口**；只读审查 vendor firewall 规则后再决定是否做状态视图。 |
| System / Administration / Startup / Services | `system.board/info/reboot`、`rc.list/init`、`luci.getVersion/getUnixtime/setLocaltime`、UCI config、procd init model | 本项目没有替换 vendor init/双域生命周期，也没有证明标准 `system`/`rc` method 存在；启动项编辑风险高。 | **隐藏**（密码页面单独处理）；不要给 LuCI view 创建通用 shell/启动脚本执行 RPC。 |
| System Password | 上游常见 `luci.setPassword`（实际 slice 中 RPC 需以抽取到的具体版本再次核验） | 设置 root 密码是安全必需，但当前设备 root/password 状态和该 RPC 实际实现/ACL 未在本轮实机证实。 | **作为单独安全任务**：先用已审查的 U7 专用后端调用 `passwd`，受限 ACL、表单校验、失败不锁死 recovery；现场验证后才能展示。 |
| System Flash / Backup / Reboot | `system.validate_firmware_image`、`system.reboot`、标准升级脚本 | 对应 OpenWrt upgrade backend 与分区布局不匹配；U7 MTD 含校准、ENV、多个 flash 区；当前没有可安全写的标准 firmware handler。 | **必须隐藏**。备份/刷写只允许经专项审查的独立工具/流程；不提供标准 LuCI flash/reboot 误导入口。 |
| Software / Package Manager | opkg/rpc package service 和可写 rootfs/feeds | U7 rootfs 是 SquashFS，运行时混合 vendor uClibc 与静态 musl 用户态；无对应 OpenWrt feeds/包数据库和持久升级语义。 | **隐藏**；软件通过构建流水线重新生成镜像，不能运行标准 opkg 修改系统。 |

## 对当前 UI/ACL 的实施要求

1. 用当前真实构建的 `rootfs-slice.tar.gz` 中各 menu JSON 和 view 源码作为版本固定输入，变更 slice 版本时重跑盘点。不要仅从主线 LuCI 的在线文档推断实际 API。
2. 对暂不支持菜单优先在 `menu.d` 做设备适配裁剪/移除，并复核 Menu/ACL 依赖；检查用户直接输入路由也无法调用未授权 RPC。保留 LuCI 登录、logout、必要静态资源。
3. `rpcd file.read` ACL 只允许状态页所需的准确 `/proc` 文件；禁止 `/etc/shadow`、密钥、整个根目录、任意命令或通配读。`file.exec` 不是 status adapter。
4. 对任何写页面分别进行空白配置、错误值、匿名访问、越权对象、后端缺失测试；先在模拟器验证，再在 U7 上由用户确认。模拟器结果不等同现场功能。
5. 需要分阶段新增 U7 adapter：先只读接口快照，再限权密码功能，之后才考虑网络/无线写操作。每个 adapter 要有输入白名单、超时、错误码、日志脱敏和操作回滚。

## 本轮可复核证据与未决项

- 自定义菜单：`openwrt-port/web/luci/files/usr/share/luci/menu.d/luci-app-wixfbr131.json`；自定义视图：`openwrt-port/web/luci/files/www/luci-static/resources/view/wixfbr131/`。
- LuCI 上游切片：`openwrt-port/ci-out/rootfs-slice.tar.gz`。本文件的通用 RPC 清单来自该归档中的 menu/view 源码静态检查。
- 启动时 rpcd session 对象和 ubus 总线成功有用户 v7.22 日志证据；当前不能声称所有页面已在实机验证。
- 尚需在实际 U7 只读确认：`ubus list`/逐对象 `ubus -v list <object>`、`/usr/share/rpcd/acl.d/` 实际授权、默认菜单经 LuCI 登录后是否被展示、root password setter 的 RPC 和行为、接口状态及 `upnpd` 的配置接口。
