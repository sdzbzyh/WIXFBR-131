# SPDX-License-Identifier: GPL-2.0-only
#
# Generic subtarget for the BCS5350 (WIXFBR-131).
#
# CPU_TYPE: MIPS32R2, o32, soft-float. The U7 vendor kernel is built with
# CONFIG_MIPS32_R2 and its modules carry vermagic "MIPS32_R2 32BIT"; the
# CPU probe labels the core "MIPS 4KEc" but the working kernel proves the
# core executes MIPS32R2 code. 24kc codegen matches that intersection.

ARCH:=mips
CPU_TYPE:=24kc
SUBTARGET:=generic
BOARDNAME:=Generic BCS5350
FEATURES+=squashfs

define Target/Description
	Build firmware for the Gemtek WIXFBR-131 (Beceem BCS5350).
	Stage-1 hybrid mode: OpenWrt userland on the vendor 2.6.29.4 kernel.
endef
