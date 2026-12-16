# U7.bin / U9.bin 静态分析与解包记录

## 结论

两份 16 MiB 镜像都经 GitHub Actions 上的 `unsquashfs 4.7.5` 确认为**有效 SquashFS 4:0** 文件系统，压缩方式为 **LZMA**，块大小 131,072 字节。`root_inode` 是打包引用（metadata block offset + 块内偏移），不是直接字节偏移；`analysis/inspect_images.py` 已按该格式解析。

Actions 使用 root 权限静态解包，U7、U9 均以状态码 0 完成，包含的设备节点也都成功创建。没有执行固件程序、挂载镜像或启动模拟器。完整文件树以保留 Unix 文件类型/权限等信息的 tar.gz 存档提交于 `analysis/rootfs/`：

| 镜像 | inode / tar members | 普通文件 | 普通文件字节数 | 目录 | 符号链接 | 字符设备 | 块设备 | 压缩归档大小 | SHA-256 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| U7 | 795 | 526 | 26,128,423 | 74 | 157 | 31 | 7 | 10,071,662 | `64d5014eb0348d1b527c61d2a8cbb75cefe8298848c3118b5490f4299d58a811` |
| U9 | 793 | 524 | 26,122,857 | 74 | 157 | 31 | 7 | 10,071,738 | `14d37880797c6afa52477e0373bd8cac282bd322f4a27cb90ddfb2eafc801ee6` |

恢复完整目录树（需要 GNU tar）：

```sh
mkdir -p /tmp/U7-rootfs /tmp/U9-rootfs
tar -xzf analysis/rootfs/U7-rootfs.tar.gz -C /tmp/U7-rootfs
tar -xzf analysis/rootfs/U9-rootfs.tar.gz -C /tmp/U9-rootfs
```

两个树都含启动日志提到的 `/boot/uImageWP`、`/boot/uImageNP`、`/boot/macxvi350.bin`。它们还包含 `etc/passwd`、`etc/server.pem` 等固件原始配置/证书文件；按你的要求完整归档已提交。注意该 GitHub 仓库目前是公开的。

## 原始镜像指纹与 SquashFS 字段

| 文件 | 大小 | SHA-256 | inode 数 | `bytes_used` | 创建/追加时间 |
|---|---:|---|---:|---:|---|
| `U7.bin` | 16,777,216 字节 | `50b244829be1c7cdc3c1dcfaa341cd7fa1a31fcd1c0893146bddf5067f3a0c7e` | 795 | 8,724,885 字节 | 2013-06-07 02:34:30 UTC |
| `U9.bin` | 16,777,216 字节 | `334bf0ee1ab50bdcfafaf6a1a65ed266dea6b5b27ada864f2f72369e848635f6` | 793 | 8,724,402 字节 | 2011-11-18 09:15:10 UTC |

两者均以 `hsqs` 开头，主/次版本为 `4.0`，compression ID `2` 对应 LZMA。两个镜像在相同偏移共有 6,862,626 个字节；最大共享区段为 `0x5a–0x617d4`（399,226 字节）及 `0x853000–0xc00000`（3,854,336 字节）。完整区域列表和打包 root inode 字段见 `analysis/manifest.json`。共享区域含填充值，不可直接等同于相同文件。

## U-Boot 内核镜像

启动日志表明设备使用 U-Boot 1.3.4、MIPS 4KEc、Linux 2.6.29.4。已从 U7/U9 中定位 4 个 U-Boot legacy kernel image，验证 header CRC 与 payload CRC，再解压 gzip payload：

| 输入 | 偏移 | 路径 | gzip payload | 解压后 raw 大小 | 构建标识 |
|---|---:|---|---:|---:|---|
| U7 | `0x3b1e11` | `/boot/uImageWP` | 1,449,936 字节 | 3,287,472 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#200` / 2013-06-07 |
| U7 | `0x23c856` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#199` / 2013-06-07 |
| U9 | `0x3b198d` | `/boot/uImageWP` | 1,449,935 字节 | 3,287,472 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#200` / 2011-11-18 |
| U9 | `0x23c3d2` | `/boot/uImageNP` | 1,529,211 字节 | 3,466,708 字节 | Linux 2.6.29.4 / GCC 4.3.2 / `#199` / 2011-11-18 |

原始 `.uImage` 和解压后的 `.kernel.bin` 位于 `analysis/extracted/`；CRC、哈希、load/entry 地址和版本字符串见 `analysis/extracted/manifest.json`。U7/U9 同类内核主体高度一致：NP 有 157 个不同字节、WP 有 140 个不同字节，观察到的差异位于构建/版本/日期字符串区域。raw kernel 没有 ELF 符号表，不是 C 源码；进一步反汇编需适配 MIPS 的工具链。

## WiMAX processor 文件

`/boot/macxvi350.bin` 在 U7 和 U9 中均为 2,125,688 字节，SHA-256 相同：`8bf6fd1a2db30adbe097fc7a335a0d807a2c664ab61bec851beaed412386af3a`。它不以 ELF magic 开头，前几条字节按大端 MIPS 指令可解为 `lui`、`ori`、`lw`、`addiu`、`sw`，与启动日志“加载到 `0xBFC00000` 并启动 WiMax Processor”相符；尚未做完整反汇编。

## Actions 记录与文件清单

- `.github/workflows/firmware-format-probe.yml`：安装并运行标准 `unsquashfs 4.7.5`，以 root 解包；提交完整 tar.gz 文件树与诊断日志，不另外上传 rootfs artifact。
- `analysis/actions-probe/U7-summary.txt`、`U9-summary.txt`：超级块验证。
- `analysis/actions-probe/U7-extract.txt`、`U9-extract.txt`：完整解包统计。
- `analysis/actions-probe/U7-files.txt`、`U9-files.txt`：深度最多 3 层的路径/大小列表。
- `analysis/actions-probe/tree-stats.txt`、`overview.txt`：文件数、字节数和退出状态。

## 可复现

```sh
python3 analysis/inspect_images.py
python3 analysis/inspect_images.py --json
python3 analysis/extract_uimages.py
```

Python 脚本只依赖标准库。完整 SquashFS 提取用 Actions workflow 完成；没有在本地执行固件内程序或模拟设备。

第三方固件可行性评估见 [`third-party-firmware-assessment.md`](third-party-firmware-assessment.md)。
