# U7 Buildroot toolchain and ABI probe — current status

Scope is **U7 only**. This is a host-side build experiment; it does not modify any firmware image or device, and it is not BCS5350 board support. No U9 data was read or used for this work.

## Current result

A minimal Buildroot configuration was generated and normalized successfully in the pinned Buildroot checkout (`86c51b8c886a22f47e2b336cb2d51c785f267cd2`). Its resolved architecture settings are MIPS32R2, big-endian, O32, and soft-float. The internal toolchain uses **uClibc-ng 1.0.60** and Linux 6.1.195 headers; these are compiler-probe settings, not the U7 Linux 2.6.29.4 runtime baseline. No kernel or device image was selected.

The local sandbox lacks `/usr/bin/file` and other Buildroot host prerequisites, so the build was run in Actions. The successful run [`50001788396`](https://github.com/sdzbzyh/WIXFBR-131/actions/runs/50001788396) built the cross toolchain and passed the ELF probe checks: ELF32, big-endian MIPS, O32, MIPS32R2, and soft-float. An earlier run's readelf annotation showed flags `0x70001007` (`o32`, `mips32r2`), ISA `MIPS32r2`, and `FP ABI: Soft float`. The successful run used the cross toolchain's MIPS-aware `objdump`; its artifact contains the compiler report, ELF headers/attributes, disassembly, and probe ELF.

Two earlier build issues were isolated and addressed for this compiler-only experiment: (1) uClibc-ng 1.0.60's `adjtimex.c` calls `syscall()` without including its declaration under Buildroot GCC 15.3.0; a narrow local patch fixes that declaration, and (2) uClibc-ng collides with duplicate socket structures when built against Linux 2.6.29 headers, so the probe uses 6.1.195 headers instead. Neither workaround proves that this libc can run on U7's old kernel or is compatible with the vendor uClibc 0.9.30.

## Configuration provenance

The reproducible minimal defconfig is [`buildroot-u7-probe.defconfig`](buildroot-u7-probe.defconfig). It does not select a board, kernel, bootloader, or flash image. Recreate the scratch configuration with:

```sh
git clone --depth 1 --filter=blob:none https://github.com/buildroot/buildroot.git /tmp/wixfbr-buildroot
probe_defconfig=/tmp/wixfbr-u7-probe.defconfig
cp analysis/buildroot-u7-probe.defconfig "$probe_defconfig"
printf 'BR2_GLOBAL_PATCH_DIR="%s/analysis/buildroot-patches"\n' "$PWD" \
  >> "$probe_defconfig"
make -C /tmp/wixfbr-buildroot \
  BR2_DEFCONFIG="$probe_defconfig" defconfig
```

Buildroot normalization resolved `BR2_ENDIAN="BIG"`, `BR2_GCC_TARGET_ABI="32"`, and `BR2_UCLIBC_MIPS_ABI="O32"`. It selected its in-tree uClibc-ng configuration (`package/uclibc/uClibc-ng.config`), which is not the U7 vendor uClibc 0.9.30. The defconfig is checked in solely to reproduce this ABI experiment; it is not a supported product configuration.

## GitHub Actions execution

The U7-only workflow is [`buildroot-u7-abi-probe.yml`](../.github/workflows/buildroot-u7-abi-probe.yml). It installs host packages on an Ubuntu runner, checks out Buildroot at the fixed commit above, applies the narrowly scoped uClibc-ng declaration patch in [`buildroot-patches/uclibc/`](buildroot-patches/uclibc/), builds only the cross toolchain, compiles the small C source in [`buildroot-u7-abi-probe.c`](buildroot-u7-abi-probe.c), and saves compiler/readelf/objdump logs plus the ELF as a workflow artifact. It does not execute the MIPS program, construct a rootfs, access a device, or modify firmware. The older format workflow was narrowed to U7-only and now runs on U7 image changes or manual dispatch; it no longer processes the paused U9 image.

The sandbox still lacks the host packages, so repeat builds must run in Actions. The successful workflow artifact and logs are attached to [run `50001788396`](https://github.com/sdzbzyh/WIXFBR-131/actions/runs/50001788396).

## Compatibility limits

- U7 runtime evidence is Linux 2.6.29.4, MIPS 4KEc / MIPS32 Release 2, O32 soft-float, with vendor uClibc 0.9.30. Matching endianness, ABI name, and float mode alone does not establish runtime or libc compatibility.
- The current compiler-only probe selects Linux 6.1.x headers because uClibc-ng failed to compile against 2.6.29 headers with duplicate socket structure definitions. Those 6.1.x headers may expose interfaces unavailable in U7's 2.6.29.4 kernel; they are not a candidate runtime baseline. Vendor ioctl definitions, private interfaces, kernel behavior, and old-libc symbol/version compatibility remain unverified.
- Buildroot upstream does not provide BCS5350 board support. Do not build or describe this as a U7 boot image, and do not use Malta/QEMU or RT305x settings as a surrogate device target.
- No rootfs, SquashFS, flash layout, boot chain, or device write was produced or tested.

## Next safe steps

1. The compiler/ELF probe is complete for big-endian MIPS32R2, O32, and soft-float. Keep the Actions artifact as the reproducibility record; rerun only if its pinned source/configuration changes.
2. Next, evaluate the libc/runtime gap: Buildroot's uClibc-ng 1.0.60 built only with a local prototype declaration patch and 6.1.195 headers. Compare its public ELF/link requirements against U7's existing uClibc 0.9.30 artifacts without executing firmware binaries, and determine whether the produced libc/toolchain is useful at all for U7.
3. Do not infer that this 6.1-header toolchain can run on the U7 2.6.29.4 kernel. Any runtime test must be isolated; do not run extracted device binaries on the host.
4. If the modern libc baseline cannot meet the U7 kernel/runtime constraints, evaluate a separately sourced/maintained uClibc 0.9.30 toolchain or a mixed-runtime strategy. Do not label it compatible without tested evidence.
5. Only after those checks consider a rootfs prototype that preserves the known U7 kernel/module startup contract. Any candidate image must remain separately labeled, retain the original, and document validation limits. No programmer or device action is authorized by this experiment.

See [`u7-os-options.md`](u7-os-options.md) for the broader build-system comparison and [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md) for the user-provided U7-only runtime evidence.
