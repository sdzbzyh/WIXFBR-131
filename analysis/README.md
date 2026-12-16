# U7.bin / U9.bin 静态取证记录

## 当前结论与边界

收到的 U-Boot 启动日志提供了关键背景：设备使用 U-Boot 1.3.4、MIPS 4KEc、Linux 2.6.29.4、128 MiB RAM 和 16 MiB Flash。日志中的设备文件系统读取器将文件系统标为 `(4:0), swap=1`，并成功从地址 0 按路径读取 `/boot/uImageWP`、`/boot/uImageNP`、`/boot/macxvi350.bin`。因此，不能仅凭标准超级块字段不一致就断言镜像无效或已加密；`swap=1` 的具体语义和厂商格式规则仍未确定。

按标准 SquashFS 4.0 超级块解释时，两个镜像的 `root_inode_reference`（U7: 419,172,311；U9: 413,339,513）均大于 `bytes_used`（U7: 8,724,885；U9: 8,724,402）。这与标准 SquashFS 4.0 的常规引用方式不符，说明还缺少该设备使用的格式变体/解读规则，或有其他封装层。

根据启动日志，已从 U7、U9 中定位并提取 4 个 U-Boot legacy kernel image（WP、NP 各一），验证了每个 U-Boot header CRC 和 payload CRC，并解压 gzip payload 得到 raw kernel binary。提取物可在 `analysis/extracted/` 查看。这是已验证的部分提取，**不是**整个根文件系统的完整解包。

还没有提取 `/boot/macxvi350.bin` 或其他文件树内容；也没有将 raw MIPS kernel 反编译为 C。后续解析完整镜像需要产品/厂商 `filesystem (4:0), swap=1` 的格式说明或读取器源码/工具。完整反编译也不能自动还原原始源码；raw kernel 没有 ELF 符号表，进一步分析需要适配 MIPS 4KEc 的反汇编/反编译工具。

## 原始镜像指纹

| 文件 | 大小 | SHA-256 | 超级块 inode 数字段 | `bytes_used` | 标准解释下根引用超界 |
|---|---:|---|---:|---:|---|
| `U7.bin` | 16,777,216 字节 | `50b244829be1c7cdc3c1dcfaa341cd7fa1a31fcd1c0893146bddf5067f3a0c7e` | 795 | 8,724,885 | 是 |
| `U9.bin` | 16,777,216 字节 | `334bf0ee1ab50bdcfafaf6a1a65ed266dea6b5b27ada864f2f72369e848635f6` | 793 | 8,724,402 | 是 |

两者前 4 字节都是 `hsqs`；字段字面值显示主/次版本 `4.0`、压缩 ID `2`、块大小 131,072 字节。超级块时间字段按 Unix 时间解读时，U7 为 `2013-06-07T02:34:30Z`、U9 为 `2011-11-18T09:15:10Z`。这些都只是字段解析，不是标准文件系统有效性认证。

两文件相同偏移有 6,862,626 个相同字节。较大的共享连续区段包括 `0x5a–0x617d4`（399,226 字节）和 `0x853000–0xc00000`（3,854,336 字节）；完整区段列表见 `analysis/manifest.json`。共享区域包含 `0xff` 填充，不能直接等同于相同代码/文件。U9 最后一个非 `0xff` 字节位于偏移 8,724,479，后面为填充；U7 文件末尾仍有非 `0xff` 数据。

## 从启动日志交叉验证的 U-Boot 内核镜像

U-Boot legacy header 的关键字段已按大端格式解析。四个镜像的 header/data CRC 均通过。架构 ID 5 对应 MIPS；OS ID 5、类型 2、压缩 ID 1 与启动日志描述的 Linux/gzip kernel 相符。逻辑路径映射以日志中的加载地址为依据：`0x9e700000` 为 WP，`0x9eb00000` 为 NP。

| 输入 | 偏移 | 设备路径 | U-Boot payload gzip 大小 | 解压后 raw 大小 | build/version 字符串 |
|---|---:|---|---:|---:|---|
| U7 | `0x3b1e11` | `/boot/uImageWP` | 1,449,936 | 3,287,472 | `2.6.29.4`, GCC 4.3.2, `#200`, 2013-06-07 10:23:16 CST |
| U7 | `0x23c856` | `/boot/uImageNP` | 1,529,211 | 3,466,708 | `2.6.29.4`, GCC 4.3.2, `#199`, 2013-06-07 10:28:22 CST |
| U9 | `0x3b198d` | `/boot/uImageWP` | 1,449,935 | 3,287,472 | `2.6.29.4`, GCC 4.3.2, `#200`, 2011-11-18 17:04:56 CST |
| U9 | `0x23c3d2` | `/boot/uImageNP` | 1,529,211 | 3,466,708 | `2.6.29.4`, GCC 4.3.2, `#199`, 2011-11-18 17:09:37 CST |

提取的 `.uImage` 包含原始 64 字节 U-Boot header 和压缩 payload；`.kernel.bin` 是 gzip 解压后的 raw bytes，并非 ELF。U7/U9 对应 WP 内核和 NP 内核的长度相同（U9 WP payload 少 1 字节）。按相同偏移逐字节比较，NP 仅 157 字节不同、WP 仅 140 字节不同；所有观察到的差异均落在 build/version、日期时间和相关版本字符串区域，其他字节一致。这说明两组内核二进制主体高度相同，但不代表根文件系统或其他固件文件相同。

完整 CRC、哈希、load/entry 地址、偏移及版本字符串保存在 `analysis/extracted/manifest.json`。没有在设备上运行或仿真这些镜像。

## 静态扫描观察与限制

- 原始容器里有若干 `1f 8b` 字节对；高熵数据中单独出现 gzip magic 不能确认一个有效 gzip 流。原始容器中没有找到完整的 `7f 45 4c 46` ELF magic；这不影响上面通过 U-Boot header 和 CRC 确认的 gzip kernel image。
- 若干区域熵接近 8 bit/byte。高熵可能来自压缩、加密或其他编码，不能单凭熵值断言加密。
- 当前环境没有可直接使用的 `unsquashfs`/`binwalk`；标准超级块字段亦不符合常规 SquashFS 4.0 引用关系。没有挂载镜像、执行固件、猜密钥或破解访问控制。
- 启动日志表明设备读取器还能找到 `/boot/macxvi350.bin`，但本次尚未可靠恢复该文件，也未恢复其他根文件树内容。

## 可复现

```sh
python3 analysis/inspect_images.py
python3 analysis/inspect_images.py --json
python3 analysis/extract_uimages.py
```

`inspect_images.py` 和 `extract_uimages.py` 只依赖 Python 标准库。第二个脚本仅在 U-Boot header CRC 与 payload CRC 均通过时输出提取物，并写出 `analysis/extracted/manifest.json`；输出到 `analysis/extracted/`。脚本不会执行任何提取出的固件。
