# uboot-port — uBootKit → 设备 U-Boot 适配工作区

方案与路线见 [`analysis/ubootkit-uboot-adaptation.md`](../../analysis/ubootkit-uboot-adaptation.md)（中文）。

- `uboot.bin` — 从 `U7.bin` [0xC00000,0xC40000) 提取的厂商 U-Boot（1.3.4-svn1656，参考件，勿改）。
- `analyze_uboot.py` — 静态分析工具（布局/关键字符串/命令表还原）：

```sh
python3 openwrt-port/uboot-port/analyze_uboot.py | less
```

- uBootKit 的 U-Boot 侧源码（failsafe 框架 + net/httpd + net/tcp 等）：
  `openwrt-port/vendor/ubootkit-uboot/`。

工作阶段：A 侦察（进行中）→ B failsafe 载荷（TFTP+go 可载入，低风险）→
C 整体替换（≤256 KiB，需用户授权 + 编程器救砖准备）。
