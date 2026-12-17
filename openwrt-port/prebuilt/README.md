# prebuilt/ — 自研静态组件二进制（中文）

均为 zig-cc 交叉构建（`mips-linux-musleabi`，MIPS32R2，o32，soft-float，静态 musl，
与 U7 2.6.29 内核兼容），源码与构建参数见 `openwrt-port/build/` 与
`openwrt-port/web/ubkform.c`、`openwrt-port/web/ubkmtd.c`。入仓保证 CI 与本地一致。

| 文件 | 来源 | 用途 |
|---|---|---|
| bin/jshn | openwrt/libubox（构建脚本见 build/README） | JSON shell 工具 |
| bin/ubus | openwrt/ubus | ubus CLI |
| bin/uci | openwrt/uci（真实工具；运行时由 overlay 的 /usr/bin/uci 包装器路由） | UCI 配置工具 |
| sbin/ubusd | openwrt/ubus | ubus 总线守护 |
| bin/ubkform | web/ubkform.c | uBootKit CGI 表单/上传解析 |
| bin/ubkmtd | web/ubkmtd.c | uBootKit 分区擦写/读回校验（仅 CGI 显式确认后调用） |
