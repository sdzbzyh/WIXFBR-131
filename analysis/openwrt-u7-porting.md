# WIXFBR-131 OpenWrt bring-up — U7-only scope

**Active scope (user instruction, 2026-12-16): U7 only. U9 work is paused.** Do not inspect, extract, compare, patch, rebuild, or otherwise analyze `U9.bin` / its rootfs until the user explicitly resumes that work. Existing historical U9 reports remain unchanged; this plan and future implementation should use only U7 evidence.

## 2026-12-17 update — Stage 1 delivered: OpenWrt userland hybrid

Per the user's instruction to port OpenWrt, the Stage 1/2 work below has been implemented as the [`openwrt-port/`](../openwrt-port/README.md) build tree:

- **Delivered:** `artifacts/openwrt-u7/U7-openwrt-stage1.bin`, a 16 MiB candidate image = OpenWrt userland layer (static MIPS32R2 big-endian musl `ubusd`/`ubus`/`uci`/`jshn`, `/etc/config/*`, uci-defaults, banner, guarded `/etc/inittab` patch adding `/etc/openwrt.rc` + the validated serial-shell line) on the U7 vendor kernel/modules/NP-WP contract, with all other vendor files byte-identical and the tail from `0x00c00000` preserved from `U7.bin`.
- **Verified offline:** builder-level member-by-member comparison, ELF ABI checks, 16 unit tests (`openwrt-port/tests/`), deterministic rebuild (identical SHA-256). No hardware writes or boot tests were performed; the on-device checklist is in [`openwrt-port/docs/port-status.md`](../openwrt-port/docs/port-status.md).
- **Toolchain result (Stage 1 requirement):** a big-endian MIPS32R2 o32 soft-float static-musl toolchain was assembled (zig cc) and validated against the U7 ELF metadata (same class/endian/ABI/ISA flags as vendor binaries); uClibc 0.9.30 remains in place for vendor programs, so no libc collision exists.
- **Tree overlay:** `openwrt-port/target/wixfbr131` (OpenWrt v25.12.6 conventions) reserves the target and assembles the same factory image in-tree via the shared builder; it is not yet executed end-to-end (sandbox cannot build the OpenWrt toolchain) and its `KERNEL_PATCHVER` is a placeholder — stage 4 kernel work remains blocked as described below.

The remainder of this document is the pre-implementation plan and evidence review; it remains accurate as the rationale for the staged design.

## Current answer

OpenWrt work can begin from U7, but the evidence supports a **U7-specific staged port**, not a directly reusable upstream device target. The U7-derived serial-shell candidate has been reported by the user to boot into the NP Linux ash shell. We now have a runtime U7 `/proc/cmdline`, `/proc/mtd`, dmesg, module list, and interface list. This is a practical test baseline for an eventual U7 iteration.

The nearest upstream OpenWrt development target found is `malta/be`, not a WIXFBR-131 target:

- OpenWrt `target/linux/malta/Makefile` labels Malta as a QEMU board and provides `le`, `be`, `le64`, and `be64` subtargets.
- At OpenWrt commit `113edb8ac59ca19181894dcf1717fa5e76f7414e`, `target/linux/malta/be/target.mk` selects `ARCH=mips`, `CPU_TYPE=24kc`, and big-endian; its `config-default` selects MIPS32 R2. Its README explicitly describes the Malta images as QEMU prototypes.
- The RT305x `ramips` target is `mipsel`/little-endian and targets Ralink systems. RT3050F is the user-confirmed auxiliary iNIC, not this device's main SoC. Do not use the `ramips/rt305x` machine profile as the WIXFBR-131 target.

Malta BE is therefore a possible **toolchain and user-space ABI experiment only**. Its board support, memory map, drivers, image format, and QEMU boot image are not a BCS5350 implementation. U7's CPU reports `MIPS 4KEc V7.0`; its Linux modules report MIPS32 R2/o32 soft-float. That is encouraging for a big-endian MIPS userland experiment, but it does not establish that Malta's 24kc-generated instructions or kernel can run on this SoC; the compiler output must be checked before use.

## U7 runtime baseline available

The user reports that the U7 candidate built in this repository was used on the device and supplied this runtime evidence:

- `console=ttyS0`, `boot_select=0`, `root=/dev/mtdblock0`, `rootfstype=squashfs`, `init=/init_np`; `/proc/mtd` labels mtd0 as `fs0`. This run entered the NP ash shell.
- Linux 2.6.29.4, MIPS 4KEc, firmware banner `01.01.10.999 (06/07/2013)`.
- Kernel-visible/user-defined memory range `49M@438M`; this is one NP Linux view only, not the capacity or mapping of both board RAMs.
- Runtime logical MTD map and the exact user-provided test boundary are recorded in [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md). In that run mtd5 was `dsd1`.
- `rt3052_iNIC`, `bcmlan`, `bcm_gdma`, `veosm`, watchdog, and other vendor modules appeared in `lsmod`; interfaces including `bcmlan`, `br0`, `ra0`, `bcmeth`, and `veosm0` appeared in `ifconfig`. This is evidence about the current vendor Linux boot, not an OpenWrt kernel or U-Boot network driver.

The U7 rootfs is a vendor uClibc system, not an existing OpenWrt installation: the U7 archive has BusyBox and vendor `/sbin/init`, but no `opkg`, `procd`, `ubus`, or `uci` binaries/config. Thus this is not an IPK installation task; it needs an independently assembled and tested user-space rootfs. The first deliverable should be a **small, separately built user-space rootfs around the known-working U7 kernel and vendor modules**, preserving the NP/WP launch contract and the working U7 fallback. Buildroot is now the leading candidate for that first rootfs experiment because it can target generic big-endian MIPS32R2 without claiming Malta board support. OpenWrt remains viable if router-specific services/UI are required, but it needs a custom target and integration work. Neither has yet been validated against U7's 2.6.29.4 kernel and uClibc ABI.

## Proposed stages

### Stage 1 — U7-only ABI/build probe (offline)

The current workspace has no `mips-linux-gnu-gcc`, `mips-openwrt-linux-musl-gcc`, `mipsel-linux-gnu-gcc`, or `qemu-system-mips`. Buildroot's current source configuration includes generic big-endian MIPS32R2; use that as the first cross-build harness, while treating Malta BE only as a QEMU comparison target. Build a minimal program and a small selection of user-space packages; inspect each ELF for endianness, O32 ABI, soft-float, and required ISA, then compare with U7 ELF metadata. U7 uses uClibc 0.9.30; current Buildroot offers uClibc-ng, musl, or glibc, so none should be assumed ABI-identical to the vendor libc. Preserve the vendor libc for existing programs and test any second libc/toolchain arrangement explicitly. Do not use Malta's kernel, device tree, rootfs image, or flash recipe on the hardware. If generated binaries require unsupported instructions or an incompatible libc/kernel interface, stop and choose an older or custom toolchain.

### Stage 2 — Buildroot user-space prototype on U7's existing kernel (offline first)

Create a separate rootfs staging tree; do not edit or overwrite the programmer-read U7 original. Determine whether a minimal Buildroot system can coexist with U7's 2.6.29.4 kernel and the vendor uClibc applications/modules. Keep the currently required vendor NP/WP, NFS/VEoSHM, watchdog, iNIC, network, WiMAX, and calibration paths intact until each replacement is proven. Initially exclude kernel modules, bootloader changes, `fwupgrade`, environment writes, and flash/DSD/E2P operations. Check the resulting SquashFS against the **observed fs0 logical capacity** and image constraints before even considering a candidate file. Add OpenWrt-specific services such as `netifd`/`procd` only if a concrete requirement justifies their additional integration and kernel compatibility work.

### Stage 3 — Controlled U7 user-space test

Only after the offline prototype passes ABI, dependency, rootfs-size, and startup-contract checks should a separate U7-derived test candidate be considered. User-side testing must preserve a known-good recovery copy and verify the exact intended target and read-back. The assistant will not use a programmer or write to the device. U9 remains out of scope.

### Stage 4 — Full OpenWrt kernel/platform port (blocked)

A real mainline kernel target needs a source/build baseline for BCS5350 or sufficient first-party documentation to implement and validate CPU/board initialization, clocks, interrupts, UART, memory handling, SNOR/MTD, and the Beceem GDMA/SHM/NP-WP contracts. Existing U7 binary modules are built for the old vendor kernel and cannot be assumed to load into a new OpenWrt kernel. The bootloader is an old Beceem-custom U-Boot 1.3.4 binary, but its source, configuration, and fully verified physical write map are not available. Do not fabricate a DTS, kernel config, or flash layout from unrelated Malta/ramips targets.

## Explicit blockers and safety boundaries

- No BCS5350 BSP/kernel source, build config, board register map, or mainline BCS5350 target has been established in this workspace.
- The working U7 run exposes a **logical** Linux MTD map. It does not establish programmer file coverage, physical chip identity/addresses, complete write mapping, or recovery safety.
- The current U7 Linux-visible memory figure cannot be used to infer the other SoC's RAM or combine the two devices' RAM sizes.
- The U7 run proves the supplied candidate reached NP Linux/ash; it does not prove U9, all device services, long-term stability, or OpenWrt compatibility.
- Do not run `adjust_power`, `wifi_eeprom save`, `setmac`, `wifi_default.sh`, `SaveExtE2P`, `fwupgrade`, or any unreviewed MTD/U-Boot write path as part of bring-up.

## Source references (upstream files read at the pinned OpenWrt commit above)

- [`target/linux/malta/Makefile`](https://github.com/openwrt/openwrt/blob/113edb8ac59ca19181894dcf1717fa5e76f7414e/target/linux/malta/Makefile)
- [`target/linux/malta/be/target.mk`](https://github.com/openwrt/openwrt/blob/113edb8ac59ca19181894dcf1717fa5e76f7414e/target/linux/malta/be/target.mk)
- [`target/linux/malta/README`](https://github.com/openwrt/openwrt/blob/113edb8ac59ca19181894dcf1717fa5e76f7414e/target/linux/malta/README)
- [`target/linux/ramips/Makefile`](https://github.com/openwrt/openwrt/blob/113edb8ac59ca19181894dcf1717fa5e76f7414e/target/linux/ramips/Makefile)
