# U7 platform: OS/build-system alternatives

Scope is **U7 only**, per the user's instruction to pause U9 analysis. No U9 files or data were used for this comparison.

## Recommendation

For the first practical U7 adaptation, use **Buildroot to assemble a minimal custom root filesystem around the known-working U7 vendor kernel and modules**. This is more suitable than beginning with a full OpenWrt board port because the current evidence points to a legacy, vendor-specific MIPS platform with a small Linux-visible memory budget, two NP/WP roles, and modules tied to Linux 2.6.29.4. Buildroot lets the rootfs/package set be tailored without pretending there is an upstream BCS5350 board target.

This is a recommendation about the **rootfs build system**, not a claim that Buildroot supplies a BCS5350 kernel, bootloader, or ready-made distribution. The first Buildroot rootfs must preserve the U7 kernel's startup contract and proprietary drivers until replacements are proven.

## Comparison

| Option | Suitability for U7 | Strength | Main blocker/cost | Recommendation |
|---|---|---|---|---|
| **Buildroot** | **Best first prototype** | Small, configurable rootfs/toolchain; upstream includes generic big-endian MIPS32R2 architecture settings; can focus on the observed U7 12 MiB `fs0` budget and keep the existing kernel. | Not a BCS5350 BSP; no complete package-feed/upgrade lifecycle by default. Current Buildroot's uClibc-ng/musl/glibc is not automatically ABI-identical to U7's uClibc 0.9.30. | Build a minimal offline rootfs first; preserve U7 libraries and vendor programs where required; validate the mixed/new libc plan before any image candidate. |
| **OpenWrt** | Possible, but higher initial integration cost | Router-oriented networking, `netifd`, `procd`, LuCI, package feeds and established image tooling. | No BCS5350 target. Malta BE is QEMU-only; `ramips/rt305x` is little-endian and is not the main SoC. A real target needs board/kernel integration and compatible kmods/services. | Revisit if router-specific management/UI is a firm requirement; initially reuse only selected packages/services after compatibility tests. |
| **Yocto/OpenEmbedded** | Possible for a maintained product, overkill for first bring-up | Strong recipe/layer model, repeatable product builds, custom distro and package-generation controls. | Needs the same missing BCS5350 BSP/kernel/bootloader work; much greater setup and maintenance cost than a minimal rootfs prototype. | Consider only if this becomes a longer-term product with maintainers and a source BSP. |
| **General-purpose distro (e.g. Debian/Alpine)** | Not a good first choice | Familiar package managers and broad user-space software. | No confirmed ready-made image/board support for this exact legacy big-endian MIPS platform; runtime and memory footprint need validation; vendor uClibc programs/modules still require integration. | Do not start here. A generic userspace would not solve the kernel/board-support gap. |
| **RTOS / non-Linux OS** | Poor fit | Could support a new isolated design if all drivers were rewritten. | Existing working system, Linux 2.6.29.4 drivers, NP/WP coordination, GDMA/SHM, and iNIC stack are Linux-specific; this would be a near-total platform rewrite. | Not recommended for the current objective. |

## U7-specific constraints that drive the choice

- User-reported U7 candidate runtime reaches NP Linux on `console=ttyS0`; root is `fs0` (`/dev/mtdblock0`) and the observed logical `fs0` capacity is 12 MiB. Keep any candidate below this partition's limits, but do not equate this logical partition with programmer-file coverage or a safe write recipe.
- The NP kernel is Linux 2.6.29.4 on a reported MIPS 4KEc V7.0; the command line exposes `49M@438M` for this NP Linux view. Do not treat this as a measurement of the other SoC's RAM or sum of both RAMs.
- U7 user-space ELF evidence identifies big-endian MIPS O32 soft-float. The U7 rootfs contains `libuClibc-0.9.30.so`, BusyBox and vendor init, but no `opkg`, `procd`, `ubus`, or `uci` setup. Building a new rootfs means deciding how vendor binaries continue to resolve their original uClibc ABI.
- The user's `lsmod`/`ifconfig` output shows the current vendor stack (`bcmlan`, `bcm_gdma`, `veosm`, `rt3052_iNIC`, etc.) starts in this U7 run. These binary modules are for the vendor 2.6.29.4 kernel; they are not portable to a new kernel just by copying them.
- Buildroot's minimal MIPS32R2 BE/O32/soft-float configuration has been generated in an external scratch checkout, but its toolchain build is currently blocked by the missing host `/usr/bin/file` prerequisite. No target compiler or ELF probe exists yet; see [`buildroot-u7-probe.md`](buildroot-u7-probe.md).

## Suggested path

1. **Buildroot generic MIPS32R2 big-endian ABI probe:** after satisfying the host prerequisite recorded in [`buildroot-u7-probe.md`](buildroot-u7-probe.md), compile a tiny test and minimal utilities; inspect ELF class/endian, ABI, float mode, and instruction requirements against U7. This is a compiler test, not a BCS5350 image.
2. **Resolve libc/runtime strategy:** keep vendor uClibc 0.9.30 for old U7 programs, or rebuild selected components against a controlled libc. Do not assume uClibc-ng, musl, or glibc will transparently run existing vendor apps.
3. **Assemble a minimal Buildroot rootfs offline:** preserve init_np/init_wp launch behavior and required vendor modules/firmware; do not alter kernel, U-Boot, environment, DSD/E2P, or flash-write tooling.
4. **Validate image structure/size and startup dependencies** in an isolated tree. Only after those checks should a U7-derived user-space candidate be considered. U9 remains frozen.
5. **Long-term kernel port:** only pursue a new OpenWrt/Yocto kernel target if a BCS5350 source BSP or first-party hardware documentation becomes available; preserve the working U7 kernel as a recovery baseline.

## Upstream source evidence

The Buildroot source tree at commit `86c51b8c886a22f47e2b336cb2d51c785f267cd2` has generic MIPS32R2 options in `arch/Config.in.mips`, and its buildroot toolchain menu offers uClibc-ng, musl, and glibc. These generic architecture/libc options establish build-system flexibility only, not device support.

- [Buildroot `arch/Config.in.mips`](https://github.com/buildroot/buildroot/blob/86c51b8c886a22f47e2b336cb2d51c785f267cd2/arch/Config.in.mips)
- [Buildroot toolchain libc options](https://github.com/buildroot/buildroot/blob/86c51b8c886a22f47e2b336cb2d51c785f267cd2/toolchain/toolchain-buildroot/Config.in)
- OpenWrt Malta/BE is explicitly a QEMU target; see [`openwrt-u7-porting.md`](openwrt-u7-porting.md) for the pinned upstream references.
