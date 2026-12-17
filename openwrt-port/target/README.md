# WIXFBR-131 target overlay for the OpenWrt source tree

This directory mirrors `target/linux/wixfbr131/` for a real OpenWrt checkout
(tested layout: OpenWrt **v25.12.6**). It lets a normal OpenWrt tree assemble
the same stage-1 hybrid factory image that `openwrt-port/build/` produces
offline, and it reserves the target name `wixfbr131` for the future
BCS5350 kernel port (stage 4).

## Status (read this first)

* **Stage 1 hybrid image: works via `openwrt-port/build/`** (offline path is
  the validated one; it produced `artifacts/openwrt-u7/`).
* **In-tree build: written against the v25.12.6 tree conventions, not yet
  executed end-to-end in the sandbox** (the sandbox cannot run OpenWrt's full
  toolchain build: only github.com/codeload/pypi are reachable). Expect small
  fixes (paths, image.mk hooks) on first in-tree use.
* **Stage 4 kernel port (mainline kernel for BCS5350): not started.** The
  6.12 `KERNEL_PATCHVER` below is a placeholder that satisfies the build
  system; that kernel is *not* used by stage-1 images and will not boot the
  hardware. Do not flash any kernel built from this target.

## How to use

```sh
# 1. fetch an OpenWrt tree (v25.12.x) and enter it
git clone https://github.com/openwrt/openwrt && cd openwrt
git checkout v25.12.6

# 2. copy this port into the tree
cp -r /path/to/WIXFBR-131/openwrt-port .
cp -r openwrt-port/target/wixfbr131 target/linux/wixfbr131

# 3. configure for the target
cp openwrt-port/target/configs/wixfbr131.config .config
make defconfig

# 4. build the stage-1 hybrid factory image
#    (still needs the component prefix from openwrt-port/build/run_all.sh,
#     and root for mksquashfs metadata preservation)
make -j2 V=s
sudo env WIXFBR131_BUILD_DIR=$HOME/wixfbr-build make target/linux/wixfbr131/image/install V=s
```

Notes:

* Host squashfs tooling: OpenWrt's `tools/squashfs4` is built with
  `LZMA_XZ_SUPPORT=1`, so `$(STAGING_DIR_HOST)/bin/mksquashfs4` supports the
  legacy `-comp lzma` (SquashFS compression id 2) the vendor kernel mounts.
* The factory-image assembly is delegated to
  `openwrt-port/build/assemble_image.py`, the single source of truth shared
  with the offline path. It is byte-for-byte deterministic given the same
  inputs.
* The in-tree rootfs/toolchain build is intentionally *not* consumed by
  stage-1 images: they keep the validated U7 vendor kernel, modules and NP/WP
  contract and add the OpenWrt userland layer on top. Stage 4 will switch the
  recipe to `$(KDIR)/root.squashfs` + a BCS5350 kernel once that exists.

## Safety

The image assembly never touches flash, a programmer or a device. The
resulting image is a *candidate*: confirm the physical flash mapping and a
recovery path before any device-side write (see `openwrt-port/README.md`).
