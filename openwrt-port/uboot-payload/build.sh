#!/bin/sh
# build.sh — 构建 ubkk.bin（MIPS32 BE 静态裸二进制，zig 工具链）
# 用法: sh build.sh   （产物 build/ubkk.bin，加载地址 0x9E000000）
set -eu
cd "$(dirname "$0")"
mkdir -p build
ZIG=${ZIG:-}
if [ -z "$ZIG" ]; then
  if command -v zig >/dev/null 2>&1; then ZIG=zig
  else ZIG="python3 -m ziglang"; fi
fi
# -fno-builtin: 否则 printf("…\n") 会被改写成 puts 调用（曾致原地死循环）
# zig 0.17.x: mips32 BE + soft-float + -march=mips32（R1 保守档：4KEc/24KEc 通吃；r2 专属指令零发射）
$ZIG cc -target mips-linux-musleabi -msoft-float -march=mips32 -nostdlib -static \
    -std=gnu11 -O2 -Wall -fno-builtin -DCONFIG_GZIP -Isrc -Isrc/compat -Isrc/vendor_failsafe -Isrc/compat/qca_stubs -I../vendor/ubootkit-uboot/include \
    -T linker.ld -Wl,--gc-sections -Wl,--entry=ubkk_main \
    src/main.c src/netglue.c \
    src/vendor_net/tcp.c src/vendor_net/arp.c src/vendor_net/httpd.c src/vendor_net/telnetd.c src/vendor_net/dhcpd.c \
    src/vendor_failsafe/fs.c src/vendor_failsafe/modules/misc.c src/vendor_failsafe/modules/env.c src/vendor_failsafe/modules/webterm.c src/failsafe_beceem.c src/shell_wl.c src/compat/compat_env.c src/compat/compat_gunzip.c \
    -o build/ubkk.elf
# 剥离为纯二进制（入口在文件头 0 偏移 = 0x9E000000）
$ZIG objcopy -O binary build/ubkk.elf build/ubkk.bin 2>/dev/null || \
    llvm-objcopy -O binary build/ubkk.elf build/ubkk.bin
ls -l build/ubkk.bin
echo "OK: build/ubkk.bin（加载: sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000 — sqload 三参 [flash][path][mem]; go 须显式地址(实机勘误 2026-12-18)）"
