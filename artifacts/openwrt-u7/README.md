# U7 OpenWrt 镜像交付物（简体中文说明）

- `U7-openwrt.bin` — **16 MiB 编程器全片镜像**（0x00C00000 起与 U7.bin 逐字节一致，
  SquashFS 覆盖 0x0–~0xA60000，余量区全 0xFF）。仅用户自行编程器刷写。
- `U7-openwrt-rootfs.bin` — 运行时 Web 升级用纯 SquashFS（≤12 MiB，经 uBootKit
  U-Boot 侧 failsafe Web 或厂商升级通道上传）。
- `image-manifest.txt` — 清单：文件长度/长度校验、SquashFS 参数、新旧根文件系统校验、
  inittab 校验、保留区校验、构建标记、内核/uBoot 位置与摘要。
- `U7-openwrt-stage1.bin` — 阶段一历史构建产物（已被上方新镜像取代，留档比对）。

v7.3（2026-12-18）变更：**实机 themes/null 复现根因修复**——v7.2 的
`cp no-clobber 选项`在 BusyBox 1.14.3 不受支持（invalid option 被吞）→ jffs2 store
播种为空 → bind 空库盖住镜像种子 → /etc/config/luci 蒸发。三重防线：①验 /mnt/jffs2
真实挂载；②逐文件 [ -e ] 守卫播种（不覆盖既有用户配置）；③store 内 luci 就位才
bind，否则只读种子模式（主题仍可渲染）。串口标记升 v7.3 可自证。

v7.2（2026-12-18）变更：载荷升级——failsafe Web /upload 支持
**多分区刷写**（uboot/fs0/jffs2/env，PIN 门+格式校验+写后回读校验；2026-12-18 用户
决策解除"仅写 uboot 分区"边界）。框架上传窗 0xBE600000 起 12MiB（厂商 tftp_fs0
同址）。载荷 163948B sha=796301da…。

v7.1（2026-12-18）变更：**uBootKit 载荷随片**——ubkk.bin（162096B，
sha256=a7498571…）打入 fs0 根目录 `/ubkk.bin`，一次性刷写后即可从 U-Boot 加载：
`sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000`（sqload 三参 [flash][path][mem]）。
载荷=failsafe Web（备份/恢复/自更新+PIN 门）+telnetd/webterm 白名单 shell+环境编辑。
**厂商 uboot 分区（0xC00000–0xC40000）保持原版逐字节不变**——uBootKit 架构=运行时
挂载 RAM 载荷扩展在位 U-Boot，不替换 bootloader 本体。manifest 新增
uboot_payload_bytes/sha256/load_hint 三键与载荷工件互锁（测试固化）。

v7（2026-12-18）变更：修复 LuCI 主题报错（"Unable to render any theme header
template … themes/null/header … Unable to load Lua runtime"）。根因=uci 配置存储
分裂：`/usr/bin/uci` 包装器读写 jffs2 存储（/mnt/jffs2/openwrt/config），而 LuCI 的
ucode uci 模块经 libuci 直读 /etc/config——mediaurlbase 从未被 LuCI 看到→主题名
成 null→模板路径落空→误报"Lua runtime"（全站模板皆 .ut，Lua 桥本就无需）。
修复：①镜像种子 /etc/config/luci（mediaurlbase/resourcebase/lang，未挂 jffs2 亦可
渲染主题）；②openwrt.rc 播种（cp -n）后 bind-mount 存储覆盖 /etc/config（读写侧
合一，bind 失败可降级可诊断）。

v5（2026-12-18）变更：①修复 /cgi-bin/luci Bad Gateway（厂商 busybox 无 env applet，
`#!/usr/bin/env ucode` 零输出根因，shebang 直改 `#!/usr/bin/ucode`）；②/uBootKit/
独立维护站与其 CGI 端点为误添加，整套不进镜像（bootloader 管理由 uBootKit U-Boot 侧
failsafe Web 承担）；③LuCI 菜单保留（设备信息 / uBootKit 说明页 / 厂商 Web 入口）。
Web 入口：`/` → LuCI（80）；`/index.asp` 厂商 Web（8080）。

v6（2026-12-18）变更：①**修复 CGI 零输出真根因**（v5 shebang 修复仅覆盖一环）：
uhttpd 为 CGI 子进程 `clearenv()` 清空环境，`LD_LIBRARY_PATH` 不达，musl 默认
`/lib` 优先加载**厂商 libgcc_s（无 `__sync_val_compare_and_swap_4` 导出）**，
OpenWrt `libjson-c` 重定位失败 → ucode 启动即死 → 零输出 → Bad Gateway。
修复 = 新增 `/etc/ld-musl-mips-sf.path` + `/etc/ld-musl-mips.path`
（`/usr/lib/owrt-libs:/usr/lib:/lib`，loader 级搜索序，不依赖环境变量）；
②全用户态组件改 **mips32（R1）保守档** 重编（jshn/ubus/uci/ubusd/ubkform/ubkmtd，
`ext/ins` 等 R2 专属指令清零；`rdhwr` 为 TLS 标准用法，内核仿真兼容 R1），
4KEc/24KEc 通吃；③厂商 `/lib/libgcc_s.so.1` 与所有厂商源文件均未改动（安全边界）。

镜像契约、Web 入口与安全开关见 [`openwrt-port/README.md`](../../openwrt-port/README.md)。

---
# U7 OpenWrt stage-1 hybrid candidate image (offline build only)

`U7-openwrt-stage1.bin` is a 16 MiB candidate built from the programmer-read
`U7.bin` + the archived U7 rootfs (`analysis/rootfs/U7-rootfs.tar.gz`) + the
OpenWrt userland layer in `openwrt-port/`. **U7 is, per the user's
confirmation, the main/currently running firmware** (this confirms its
logical role, not which physical flash chip or address range the file
represents). No programmer/device was accessed and no image was written by
the assistant.

## What the image is

OpenWrt userland layer (static MIPS32R2 big-endian musl `ubusd`/`ubus`/`uci`/
`jshn`, `/etc/config/*`, uci-defaults, banner) running on the **validated U7
vendor kernel 2.6.29.4** with the vendor NP/WP stack, modules and boot
contract preserved byte-for-byte (except the guarded `/etc/inittab` patch).
Build details, design and status: [`../../openwrt-port/README.md`](../../openwrt-port/README.md)
and [`../../openwrt-port/docs/port-status.md`](../../openwrt-port/docs/port-status.md).

Rootfs deltas vs the U7 archive — exactly these:

* added 10 overlay files + 4 binaries (see `image-manifest.txt`; `uci` is a
  wrapper that keeps persistent config in `/mnt/jffs2/openwrt/config`, the
  layer's only persistent write area);
* `/etc/inittab` becomes:

```text
::sysinit:/setup_np.msh
::sysinit:/etc/openwrt.rc
ttyS0::respawn:-/bin/ash
```

The `ttyS0` line starts an **unauthenticated root shell** (same behavior as
the serial-shell candidate that was user-tested on hardware). Use only in a
physically controlled test setup.

## Files

* `U7-openwrt-stage1.bin` — candidate programmer-format image
* `image-manifest.txt` — SHA-256 hashes, SquashFS sizes/inodes, overlay and
  binary hashes, component pins, validation summary
* `../../openwrt-port/build/assemble_image.py` — reproducible offline builder
  (with in-build extraction/metadata/ABI validation)

## Image structure

* Exactly 16 MiB. Offset 0: rebuilt SquashFS 4:0, LZMA (id 2), 131072-byte
  blocks, no fragments; `bytes_used` 9,027,850 (observed `fs0` budget:
  12 MiB). Everything from the end of the rebuilt filesystem (4 KiB aligned,
  recorded as `preserved_tail_start` in the manifest) to EOF is byte-identical
  to the source `U7.bin`, with a hard guard at `0x00c00000` (the runtime
  `uboot` partition start). Rebuilds are deterministic (identical SHA-256).
* This byte-preservation does **not** establish the flash chip, full-chip
  read coverage, partition map, boot slot mapping, or whether full-image
  programming is appropriate.

## Verification performed

* Builder-level: rebuilt rootfs extracted and compared member-by-member
  against the U7 archive + overlay + binaries (paths, contents, symlink
  targets, modes, owners, mtimes, device nodes); only `/etc/inittab` differs
  among vendor files. Binaries verified ELF32 big-endian MIPS o32 MIPS32R2,
  statically linked (no PT_INTERP).
* Unit tests: `python3 -m unittest discover -s openwrt-port/tests -v` (16
  tests, no root needed).
* No boot test has been performed. The user's earlier hardware test applies
  to the serial-shell candidate only; this candidate adds the OpenWrt layer
  and must be re-validated on the device (checklist in
  `openwrt-port/docs/port-status.md`).

## Rebuild

```sh
pip install --user --break-system-packages ziglang cmake ninja
openwrt-port/build/run_all.sh
```

Requires root for the final assembly (ownership/device-node preservation),
python 3, gcc/make/cmake, and github.com/codeload access. The script is an
offline file builder; it contains no programmer or device-write operation.
Preserve the original inputs and independently verify the selected file and
its SHA-256 before any user-directed hardware operation. Confirm the correct
device, flash identity/capacity, acquisition coverage, write offset/mode, and
recovery path first; this repository does not establish those facts or
provide a safe programming recipe.
