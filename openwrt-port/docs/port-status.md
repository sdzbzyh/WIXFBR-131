

## 2026-12-22 一次性收尾：载荷 v4.16 / 镜像 v7.22 + LuCI 修补

- 载荷改为访问厂商 RAM environment，补齐 HTTP/TCP 上传与连接关闭路径；启动不再把完整 env（含敏感值）打印到串口；管理服务空闲超时缩为 30 分钟。`payload-emu/emu.py` 端到端 **47/47**，包括 environment 读写/备份还原（模拟环境）、上传边界、异常断连、Webterm/Telnet 和自动重启响应。该验证不等于硬件验证。
- OpenWrt 启动修正 ubusd fallback（目标旧内核没有 `getrandom`）、`/etc/group`、ubus socket 实际路径；增加 rpcd root 登录配置；删除曾开放匿名全量 ubus/uci 读写的 ACL，登录 fallback 仅在 native `session` 对象不存在时启用。源码级验证中：空密码 root 登录成功、错误密码拒绝、匿名 session/file/uci 请求拒绝；仍须尽快在设备上设置 root 密码。
- LuCI 设备信息视图不再请求镜像中不存在的 `/cgi-bin/ubk/*`，也不再展示/切换不随镜像提供的 gate CGI；改为从 rpcd `file.read` 读取 `/proc` 的主机名、内核、运行时间、内存与 MTD 信息。厂商镜像没有 `system` ubus 对象，不能调用上游 status 页的 `system.board/info`。U-Boot 维护页更正加载命令为 `go 0x9E000000`，删除“每次上电有 failsafe 窗口”及可免拆焊修复 bootloader 的误导说法；当前 Linux 镜像不改写厂商 U-Boot 分区。
- LuCI 层的 host-side emulator 冒烟测试发现 rpcd/uhttpd 能启动，空密码/错误密码的登录判定正确；匿名 ubus RPC 被拒绝。浏览器完整页面巡检尚受 qemu-user 网络邻居表 netlink 转换缺口影响（host-hints 请求超时），因此不能宣称所有页面已在浏览器模拟器通过。硬件验证仍待执行。
- 未实机验证：任何 flash 写操作；请不要把 emulator 成功当作刷写许可。刷写前备份整片，并保留可用编程器/恢复方案。reset-all 仍拒绝；环境恢复是 merge-only，不会抹除未指定项。Telnet、空密码 root 和 Web 管理面暴露仍是安全风险，先设置强口令并限制管理网访问。
- 旧载荷启动时曾把完整环境变量打印至串口日志，旧日志可能包含 `clientkey` 等敏感数据，不要公开或转发旧串口日志。
