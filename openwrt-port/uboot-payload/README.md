# uboot-payload — uBootKit U-Boot 侧一次性构建（脚手架）

目标：完整功能 uBootKit（failsafe 环境变量挂载 + 网页砖机修复 + telnetd + TFTP 盲恢复），
**不拆焊、不重编厂商 U-Boot**（DDR 训练运行时校准，重编=砖）。

## 架构（已定稿，见 ../docs/uBootKit-移植方案.md）

- **厂商 U-Boot 逐字节保留**，只改 ENV（env-hook 配方）：`bootcmd` 前插
  `sqload 0x9E000000 ubkk.bin; go`（go 返回后 bootcmd 继续 → 天然 failsafe 窗口）。
- **payload `ubkk.bin`** = 本目录构建产物，MIPS32 BE 静态裸二进制，固定加载 `0x9E000000–0x9E700000`。
- **平台层 = 调用图直通**：厂商 U-Boot 以链接基址运行（VA=文件偏移+0x9DBFAC04），
  payload 直接 `jal` 其函数（printf/flash/eth/…）——地址表 `src/va_table.h`，
  逆向方法与证据见 `../uboot-port/RE地图.md`。
- **功能层** = `../vendor/ubootkit-uboot/` 的 failsafe/ + net/{httpd,tcp,telnetd,dhcpd,wget}.c
  **拷贝修改**（不改 vendor 原文件；拷入本目录 src/ 再适配）。

## 构建

```sh
sh build.sh          # 需 zig 0.17.x（pip: ziglang）
# 产物 build/ubkk.bin → 放入 squashfs /boot/ubkk.bin（assemble 阶段嵌入）
```

## 剩余工作（顺序）

1. **VA 表填空**（RE地图.md §五清单，逐符号机械化提取）→ getc/putc、memcpy 族、udelay/get_timer、
   malloc/free、getenv/setenv、flash 读写擦、eth init/rx/tx、NetLoop。
2. 功能层移植：httpd（80 端口）+ failsafe.cgi（env 读写/备份/恢复）+ telnetd + TFTP 盲恢复配方。
3. env-hook 配方 + 盲恢复配方写入文档与 image-manifest。
4. CI 增量：构建 ubkk.bin → assemble_image.py 嵌入 `/boot/ubkk.bin` → 测试 → 回传。
5. 自主多轮复查（含文件模式审计）。

## 安全边界

- payload 内写出口（flash_write/saveenv）仅当 uci `ubootkit.write=1`；
- 助手不写设备/编程器，用户硬件烧写。
