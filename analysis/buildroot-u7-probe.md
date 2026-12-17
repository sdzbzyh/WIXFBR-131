# U7 Buildroot toolchain and ABI probe — current status

Scope is **U7 only**. This is a host-side build experiment; it does not modify any firmware image or device, and it is not BCS5350 board support. No U9 data was read or used for this work.

## Current result

A minimal Buildroot configuration was generated and normalized successfully in the external scratch checkout `/tmp/wixfbr-buildroot` (Buildroot HEAD `86c51b8c886a22f47e2b336cb2d51c785f267cd2`). The selected architecture settings resolve to:

- MIPS, MIPS32R2, big-endian
- O32 ABI, soft-float
- Buildroot's internal toolchain with **uClibc-ng 1.0.60**
- Linux 6.1.x headers (compiler-only probe; not the U7 Linux 2.6.29.4 runtime baseline); no Linux kernel/image is selected
- BusyBox init and a static device table; tar is the only selected rootfs output

The local toolchain build is blocked because the sandbox lacks `/usr/bin/file` and other host prerequisites. In Actions, host dependency installation and MIPS configuration succeeded. The first toolchain attempt failed compiling uClibc-ng 1.0.60 with Buildroot GCC 15.3.0 because `adjtimex.c` calls `syscall()` without including its declaration; this is a source/compiler issue, not an MIPS ABI rejection. A narrowly scoped declaration patch was added. The patched retry then failed in `libc/inet/if_index.c` because 2.6.29 headers redefine socket structures already declared by uClibc-ng. With the probe changed to Linux 6.1.x headers (not a U7 runtime baseline), the cross-toolchain build succeeded in run `49993385235`. Its readelf output reports ELF32, big-endian, MIPS, flags `0x70001007` with `o32` and `mips32r2`, ISA `MIPS32r2`, and `FP ABI: Soft float`; these observed ELF attributes match the requested compiler ABI. The compile/inspection step nevertheless exited 1 after producing the readelf output. A likely cause was invoking the host `objdump` on a MIPS ELF; the workflow now uses the cross toolchain's MIPS-aware `objdump`, and records any remaining failing shell line and command as an annotation. This result does not establish compatibility with the U7 kernel or uClibc 0.9.30. Runs `49989075895` and `49991415949` contain earlier toolchain failures.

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

The current sandbox does not have the missing host packages, so this workflow must run in Actions to get a build result. Its artifact and logs should be reviewed before drawing any ABI conclusion.

## Compatibility limits

- U7 runtime evidence is Linux 2.6.29.4, MIPS 4KEc / MIPS32 Release 2, O32 soft-float, with vendor uClibc 0.9.30. Matching endianness, ABI name, and float mode alone does not establish runtime or libc compatibility.
- The current compiler-only probe selects Linux 6.1.x headers because uClibc-ng failed to compile against 2.6.29 headers with duplicate socket structure definitions. Those 6.1.x headers may expose interfaces unavailable in U7's 2.6.29.4 kernel; they are not a candidate runtime baseline. Vendor ioctl definitions, private interfaces, kernel behavior, and old-libc symbol/version compatibility remain unverified.
- Buildroot upstream does not provide BCS5350 board support. Do not build or describe this as a U7 boot image, and do not use Malta/QEMU or RT305x settings as a surrogate device target.
- No rootfs, SquashFS, flash layout, boot chain, or device write was produced or tested.

## Next safe steps

1. Run the U7-only Buildroot Actions workflow and review its artifact/logs. It builds the toolchain and emits an ELF probe; it does not run the target program or create a rootfs.
2. Confirm ELF32, big-endian, MIPS32R2, O32, soft-float, and instruction baseline from the actual compiler output and ELF attributes. Do not infer compatibility from defconfig selections alone.
3. Only after the toolchain result, consider testing a minimal utility against a copy of the U7 0.9.30 runtime in an isolated environment. Do not run extracted device binaries on the host.
4. If this Buildroot uClibc-ng baseline cannot match the required legacy runtime, stop and evaluate a separately sourced/maintained uClibc 0.9.30 toolchain or mixed-runtime strategy. Do not label it compatible without a tested ABI/runtime result.
5. Only after those checks consider a rootfs prototype that preserves the known U7 kernel/module startup contract. Any candidate image must remain separately labeled, retain the original, and document validation limits. No programmer or device action is authorized by this experiment.

See [`u7-os-options.md`](u7-os-options.md) for the broader build-system comparison and [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md) for the user-provided U7-only runtime evidence.
