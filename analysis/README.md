# U7.bin / U9.bin 静态取证记录

## 结论

根据 U-Boot 启动日志及 GitHub Actions 的标准工具验证，U7、U9 均是 **有效的 SquashFS 4:0 文件系统**，压缩方式为 **LZMA**，块大小 131,072 字节。先前报告把 64 位 `root_inode` 字段误当作直接字节偏移；SquashFS inode reference 实际是打包值（高位为 metadata block offset，低 16 位为该块内偏移）。`analysis/inspect_images.py` 已修正该解析。先前关于标准 SquashFS 根引用越界的结论应作废。

GitHub Actions 上的 `unsquashfs 4.7.5` 已对两个镜像成功列举超级块并提取文件树。日志显示 U7 有 795 个 inode、U9 有 793 个 inode；在非 root runner 上，普通文件、目录和符号链接已提取，但 38 个设备节点因缺少 root 权限未能创建，所以提取命令以状态码 2 结束，**这不是文件系统解析失败**。Actions 记录的提取摘要分别为：

- U7：创建 526 个普通文件、74 个目录、157 个符号链接；未创建 38 个设备节点。
- U9：创建 524 个普通文件、74 个目录、157 个符号链接；未创建 38 个设备节点。
- 两者都能从镜像中找到启动日志提到的 `uImageWP`、`uImageNP`、`macxvi350.bin` 等路径。

Actions 的详细日志和 374 条（深度最多 3 层）文件清单已提交在 `analysis/actions-probe/`。Actions runner 生成过完整根文件树归档，但由于文件清单含有 `etc/passwd` 和 `etc/server.pem` 这类需要检查的敏感候选文件，我已删除未审查的公开 artifact；**未把完整根文件树提交到公开仓库**。当前工作已证明完整文件树可以在 Actions 上解包，接下来应先扫描/审查凭据和私钥候选，再决定是否提交经过脱敏的树。仅凭文件名不能断言 `server.pem` 一定含私钥。

## 镜像指纹

| 文件 | 大小 | SHA-256 | SquashFS inode 数 | 文件系统大小 | 创建/追加时间（工具解析） |
|---|---:|---|---:|---:|---|
| `U7.bin` | 16,777,216 字节 | `50b244829be1c7cdc3c1dcfaa341cd7fa1a31fcd1c0893146bddf5067f3a0c7e` | 795 | 8,724,885 字节 | 2013-06-07 02:34:30 UTC |
| `U9.bin` | 16,777,216 字节 | `334bf0ee1ab50bdcfafaf6a1a65ed266dea6b5b27ada864f2f72369e848635f6` | 793 | 8,724,402 字节 | 2011-11-18 09:15:10 UTC |

两文件前 4 字节都是 `hsqs`；压缩 ID `2` 对应 LZMA。两文件相同偏移有 6,862,626 个字节；最大共享区段包括 `0x5a–0x617d4`（399,226 字节）和 `0x853000–0xc00000`（3,854,336 字节）。完整区段列表见 `analysis/manifest.json`。共享区域包含填充值，不能直接视为相同文件。

## U-Boot 内核镜像

启动日志标明设备为 U-Boot 1.3.4、MIPS 4KEc、Linux 2.6.29.4；设备读取器将文件系统标为 `(4:0), swap=1`，并按路径读取 WP、NP 内核。已从 U7/U9 中提取四个 U-Boot legacy image，验证每个 header CRC 和 payload CRC，再解压 gzip payload 得到 raw kernel binary：

| 输入 | 偏移 | 设备路径 | gzip payload | 解压后 raw 大小 | 构建标识 |
|---|---:|---|---:|---:|---|
| U7 | `0x3b1e11` | `/boot/uImageWP` | 1,449,936 字节 | 3,287,472 字节 | Linux 2.6.29.4、GCC 4.3.2、`#200`、2013-06-07 |
| U7 | `0x23c856` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4、GCC 4.3.2、`#199`、2013-06-07 |
| U9 | `0x3b198d` | `/boot/uImageWP` | 1,449,935 字节 | 3,287,472 字节 | Linux 2.6.29.4、GCC 4.3.2、`#200`、2011-11-18 |
| U9 | `0x23c3d2` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4、GCC 4.3.2、`#199`、2011-11-18 |

原始 `.uImage` 和解压后的 `.kernel.bin` 位于 `analysis/extracted/`；精确 CRC、哈希、load/entry 地址和版本字符串见 `analysis/extracted/manifest.json`。U7/U9 对应内核主体字节高度相同；按相同偏移比较，NP 有 157 个不同字节、WP 有 140 个不同字节，差异位于构建/版本/日期字符串区域。raw kernel 没有 ELF 符号表，不是 C 源码；后续反汇编需 MIPS 反汇编器。

## Actions 验证和限制

- `analysis/actions-probe/U7-summary.txt`、`U9-summary.txt`：工具确认有效 SquashFS 4:0、LZMA、块大小和 inode 数。
- `analysis/actions-probe/U7-extract.txt`、`U9-extract.txt`：解包计数及设备节点权限警告。
- `analysis/actions-probe/U7-files.txt`、`U9-files.txt`：文件路径/大小清单，扫描深度最多 3 层，不含文件内容。
- `analysis/actions-probe/overview.txt`：退出码和归档校验摘要。
- 完整文件树尚未保存在仓库中。公开仓库里不应未经检查地提交可能含密码哈希、证书或私钥的文件；这不是说所有剩余文件都不能公开，而是先审查敏感候选。

## 可复现

```sh
python3 analysis/inspect_images.py
python3 analysis/inspect_images.py --json
python3 analysis/extract_uimages.py
```

`inspect_images.py` 和 `extract_uimages.py` 只依赖 Python 标准库；镜像文件树的工具验证记录来自 `.github/workflows/firmware-format-probe.yml` 对 `unsquashfs 4.7.5` 的运行。没有执行固件或在设备上仿真。
