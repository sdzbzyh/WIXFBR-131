# U7.bin / U9.bin 静态分析与解包记录

## 结论

两份 16 MiB 镜像都已由 GitHub Actions 上的 `unsquashfs 4.7.5` 确认为**有效 SquashFS 4:0** 文件系统，压缩方式为 **LZMA**，块大小 131,072 字节。此前把 `root_inode` 当作直接文件偏移是错误的；SquashFS inode reference 是打包引用（metadata block offset + 块内偏移），`analysis/inspect_images.py` 已按此格式修正。

使用 root 权限静态解包时，U7、U9 均以状态码 0 成功完成，设备节点也全部创建；没有执行固件程序、挂载镜像或启动模拟器。启动日志中的 `/boot/uImageWP`、`/boot/uImageNP`、`/boot/macxvi350.bin` 都在提取出的文件清单中。

| 镜像 | SquashFS inode 数 | regular files | 文件字节总数 | 目录 | 符号链接 | 设备节点 | 解包退出码 |
|---|---:|---:|---:|---:|---:|---:|---:|
| U7 | 795 | 526 | 26,128,423 | 74 | 157 | 38 | 0 |
| U9 | 793 | 524 | 26,122,857 | 74 | 157 | 38 | 0 |

Actions 日志与最多 3 层的路径/大小清单提交在 `analysis/actions-probe/`。目前**没有把解包后的完整文件树提交到仓库**：清单发现了 `etc/passwd`、`etc/server.pem` 等需要先审查的敏感候选路径。文件名不能证明 PEM 文件含私钥，但在公开仓库发布完整树之前，应先检查/脱敏凭据和密钥文件。此前曾生成的未审查 rootfs artifact 已删除；当前 workflow 只上传/提交诊断日志，不再上传完整 rootfs。

## 原始镜像指纹与 SquashFS 字段

| 文件 | 大小 | SHA-256 | inode 数 | `bytes_used` | 文件系统创建/追加时间 |
|---|---:|---|---:|---:|---|
| `U7.bin` | 16,777,216 字节 | `50b244829be1c7cdc3c1dcfaa341cd7fa1a31fcd1c0893146bddf5067f3a0c7e` | 795 | 8,724,885 字节 | 2013-06-07 02:34:30 UTC |
| `U9.bin` | 16,777,216 字节 | `334bf0ee1ab50bdcfafaf6a1a65ed266dea6b5b27ada864f2f72369e848635f6` | 793 | 8,724,402 字节 | 2011-11-18 09:15:10 UTC |

两者均以 `hsqs` 开头，主/次版本字段为 `4.0`，compression ID `2` 对应 LZMA。root inode reference 的标准打包解释、区域熵和两个镜像共享的连续数据区段见 `analysis/manifest.json`。两文件相同偏移有 6,862,626 个字节；共享区域包含填充值，不能直接等同于相同代码/文件。

## U-Boot 内核镜像

启动日志表明设备使用 U-Boot 1.3.4、MIPS 4KEc、Linux 2.6.29.4。已从 U7/U9 中定位 4 个 U-Boot legacy kernel image，分别验证 header CRC、payload CRC，并解压 gzip payload：

| 输入 | 偏移 | 路径 | gzip payload 大小 | 解压后 raw 大小 | 构建标识 |
|---|---:|---|---:|---:|---|
| U7 | `0x3b1e11` | `/boot/uImageWP` | 1,449,936 字节 | 3,287,472 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#200` / 2013-06-07 |
| U7 | `0x23c856` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#199` / 2013-06-07 |
| U9 | `0x3b198d` | `/boot/uImageWP` | 1,449,935 字节 | 3,287,472 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#200` / 2011-11-18 |
| U9 | `0x23c3d2` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#199` / 2011-11-18 |

原始 `.uImage` 和解压后的 `.kernel.bin` 位于 `analysis/extracted/`；CRC、哈希、load/entry 地址和完整版本字符串见 `analysis/extracted/manifest.json`。相同类型的 U7/U9 内核主体高度一致：NP 有 157 个不同字节、WP 有 140 个不同字节，差异位于构建/版本/日期字符串区域。raw kernel 没有 ELF 符号表，不是 C 源码；继续反汇编需要 MIPS 工具链/反编译器。

## Actions 记录

- `.github/workflows/firmware-format-probe.yml` 在当前分支运行标准工具，并且只保留诊断日志/清单，不保留完整 rootfs artifact。
- `analysis/actions-probe/U7-summary.txt`、`U9-summary.txt`：标准工具对 SquashFS 超级块的验证结果。
- `analysis/actions-probe/U7-extract.txt`、`U9-extract.txt`：成功解包计数。
- `analysis/actions-probe/U7-files.txt`、`U9-files.txt`：最多 3 层的路径/大小清单。
- `analysis/actions-probe/tree-stats.txt`、`overview.txt`：regular file 数量、字节数、退出码。

## 可复现

```sh
python3 analysis/inspect_images.py
python3 analysis/inspect_images.py --json
python3 analysis/extract_uimages.py
```

两个 Python 脚本只依赖标准库。SquashFS 完整提取由 Actions workflow 使用 `unsquashfs 4.7.5` 完成；静态解包没有执行任何固件内程序。
