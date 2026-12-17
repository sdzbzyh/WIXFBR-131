# U7 Buildroot toolchain and ABI probe — current status

Scope is **U7 only**. This is a host-side build experiment; it does not modify any firmware image or device, and it is not BCS5350 board support. No U9 data was read or used for this work.

## Current result

A minimal Buildroot configuration was generated and normalized successfully in the external scratch checkout `/tmp/wixfbr-buildroot` (Buildroot HEAD `86c51b8c886a22f47e2b336cb2d51c785f267cd2`). The selected architecture settings resolve to:

- MIPS, MIPS32R2, big-endian
- O32 ABI, soft-float
- Buildroot's internal toolchain with **uClibc-ng 1.0.60**
- Linux 2.6.x headers selected via the `2.6.29` version setting; no Linux kernel/image is selected for this probe
- BusyBox init and a static device table; tar is the only selected rootfs output

The local toolchain build is blocked because the sandbox lacks `/usr/bin/file` and other host prerequisites. In Actions, host dependency installation and the MIPS configuration both succeeded, but the first toolchain build failed while compiling uClibc-ng 1.0.60 with Buildroot's GCC 15.3.0. The diagnostic was `libc/sysdeps/linux/common/adjtimex.c:18:12: error: implicit declaration of function 'syscall'`. Source inspection confirms this file calls `syscall()` without including the header that declares it; this is a source/compiler compatibility issue, not an MIPS ABI rejection. A small isolated patch to declare the call is now applied by the workflow and will be retested. No target compiler, probe ELF, ABI inspection, or rootfs archive has yet been produced. The failed Actions attempt is recorded in run `49989075895`.

## Configuration provenance

The reproducible minimal defconfig is [`buildroot-u7-probe.defconfig`](buildroot-u7-probe.defconfig). It does not select a board, kernel, bootloader, or flash image. Recreate the scratch configuration with:

```sh
git clone --depth 1 --filter=blob:none https://github.com/buildroot/buildroot.git /tmp/wixfbr-buildroot
make -C /tmp/wixfbr-buildroot \
  BR2_DEFCONFIG="$PWD/analysis/buildroot-u7-probe.defconfig" defconfig
```

Buildroot normalization resolved `BR2_ENDIAN="BIG"`, `BR2_GCC_TARGET_ABI="32"`, and `BR2_UCLIBC_MIPS_ABI="O32"`. It selected its in-tree uClibc-ng configuration (`package/uclibc/uClibc-ng.config`), which is not the U7 vendor uClibc 0.9.30. The defconfig is checked in solely to reproduce this ABI experiment; it is not a supported product configuration.

## GitHub Actions execution

The U7-only workflow is [`buildroot-u7-abi-probe.yml`](../.github/workflows/buildroot-u7-abi-probe.yml). It installs host packages on an Ubuntu runner, checks out Buildroot at the fixed commit above, applies the narrowly scoped uClibc-ng declaration patch in [`buildroot-patches/uclibc/`](buildroot-patches/uclibc/), builds only the cross toolchain, compiles the small C source in [`buildroot-u7-abi-probe.c`](buildroot-u7-abi-probe.c), and saves compiler/readelf/objdump logs plus the ELF as a workflow artifact. It does not execute the MIPS program, construct a rootfs, access a device, or modify firmware. The older format workflow was narrowed to U7-only and now runs on U7 image changes or manual dispatch; it no longer processes the paused U9 image.

The current sandbox does not have the missing host packages, so this workflow must run in Actions to get a build result. Its artifact and logs should be reviewed before drawing any ABI conclusion.

## Compatibility limits

- U7 runtime evidence is Linux 2.6.29.4, MIPS 4KEc / MIPS32 Release 2, O32 soft-float, with vendor uClibc 0.9.30. Matching endianness, ABI name, and float mode alone does not establish runtime or libc compatibility.
- The 2.6.29 kernel-header selection is a generic upstream header baseline, not the unavailable exact vendor kernel headers. Vendor ioctl definitions, private interfaces, kernel behavior, and old-libc symbol/version compatibility remain unverified.
- Buildroot upstream does not provide BCS5350 board support. Do not build or describe this as a U7 boot image, and do not use Malta/QEMU or RT305x settings as a surrogate device target.
- No rootfs, SquashFS, flash layout, boot chain, or device write was produced or tested.

## Next safe steps

1. Run the U7-only Buildroot Actions workflow and review its artifact/logs. It builds the toolchain and emits an ELF probe; it does not run the target program or create a rootfs.
2. Confirm ELF32, big-endian, MIPS32R2, O32, soft-float, and instruction baseline from the actual compiler output and ELF attributes. Do not infer compatibility from defconfig selections alone.
3. Only after the toolchain result, consider testing a minimal utility against a copy of the U7 0.9.30 runtime in an isolated environment. Do not run extracted device binaries on the host.
4. If this Buildroot uClibc-ng baseline cannot match the required legacy runtime, stop and evaluate a separately sourced/maintained uClibc 0.9.30 toolchain or mixed-runtime strategy. Do not label it compatible without a tested ABI/runtime result.
5. Only after those checks consider a rootfs prototype that preserves the known U7 kernel/module startup contract. Any candidate image must remain separately labeled, retain the original, and document validation limits. No programmer or device action is authorized by this experiment.

See [`u7-os-options.md`](u7-os-options.md) for the broader build-system comparison and [`runtime-u7-candidate-validation.md`](runtime-u7-candidate-validation.md) for the user-provided U7-only runtime evidence.
