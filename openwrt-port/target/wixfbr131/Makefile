# SPDX-License-Identifier: GPL-2.0-only
#
# Beceem BCS5350 — Gemtek CLEAR Hub Express WIXFBR-131
#
# Stage 1: OpenWrt userland on the validated U7 vendor kernel 2.6.29.4
# (hybrid factory image). See openwrt-port/target/README.md.

include $(TOPDIR)/rules.mk

BOARD:=wixfbr131
BOARDNAME:=Beceem BCS5350 (Gemtek WIXFBR-131)
SUBTARGETS:=generic
FEATURES:=squashfs

# Placeholder: stage-1 hybrid images do not use the OpenWrt-built kernel.
# A real kernel port needs BCS5350 platform support first (stage 4).
KERNEL_PATCHVER:=6.12

include $(INCLUDE_DIR)/target.mk

DEFAULT_PACKAGES += ubus uci

$(eval $(call BuildTarget))
