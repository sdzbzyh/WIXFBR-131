# SPDX-License-Identifier: GPL-2.0-only
#
# WIXFBR-131 stage-1 hybrid factory image.
#
# Assembles the full 16 MiB programmer-format candidate from:
#   - the archived U7 rootfs + openwrt-port overlay + OpenWrt userland
#     (delegated to openwrt-port/build/assemble_image.py, shared with the
#     offline build path), and
#   - the preserved U7 tail (everything from the rebuilt SquashFS end to
#     EOF is copied byte-identically from U7.bin; the hard boundary is
#     0x00c00000).
#
# Requires root (mksquashfs must preserve uid/gid and device nodes).

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/image.mk

WIXFBR131_PORT_DIR ?= $(TOPDIR)/openwrt-port
WIXFBR131_BUILD_DIR ?= $(HOME)/wixfbr-build

define Image/Build/squashfs
	@echo '   WIXFBR-131: stage-1 hybrid factory image (U7 base)'
	$(WIXFBR131_PORT_DIR)/build/assemble_image.py \
		--mksquashfs $(STAGING_DIR_HOST)/bin/mksquashfs4 \
		--unsquashfs $(STAGING_DIR_HOST)/bin/unsquashfs4 \
		--binaries-prefix $(WIXFBR131_BUILD_DIR)/target/usr \
		--output-dir $(BIN_DIR)
endef

define Image/Build
	$(call Image/Build/$(1))
endef

$(eval $(call BuildImage))
