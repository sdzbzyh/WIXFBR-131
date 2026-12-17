#!/usr/bin/env python3
"""WIXFBR-131 厂商 U-Boot（1.3.4-svn1656）静态分析工具。

用法：
    python3 analyze_uboot.py [--bin openwrt-port/uboot-port/uboot.bin]

产出（stdout）：
  1. 镜像布局（大小、0xFF 空闲区、尾部填充）
  2. 关键字符串清点（命令/网络/启动/ENV/配方）
  3. 命令表区段还原（双段映射：代码段 BASE_c=0x9DC00000，数据段 BASE_s=0x9DBFAC04）
  4. TFTP 刷写配方与启动流（stage1/stage2、bootmngr、sqload、NP 固件加载）

背景（2026-12-17 反编译结论）：
  * 处理器/平台：Beceem-5350（提示符 "Beceem-5350 # "），MIPS32 大端，U-Boot 1.3.4-svn1656 (2011-11-03)。
  * 文件布局：0x00000-0x26000 代码（VA=0x9DC00000+off），0x26000-0x2F000 字符串/只读数据
    （VA=0x9DBFAC04+off，两段的 VA 在链接视图中连续、文件里有 ~0x53FC 的空洞），
    0x323A0-0x327C0 命令表（cmd_tbl_t 24 字节/项）。
  * 内存：DRAM 高位映射（np_mem/wp_mem 划分，内核 mem=49M@438M）；常用装载址
    uImageWP=0x9CC00000、uImageNP=0x9D400000、NP固件 macxvi350.bin=0xBFC00000（go 启动）、
    TFTP 缓冲=0xBE600000。
  * 无 httpd（Web 服务）；有 TFTP/DHCP/BOOTP/PING、sf (SPI flash)、autoscr、loadb/loady。
  * 双 ENV（USE ENV0/ENV1 flash address 提示），boot_select 0|1 选 fs0/fs1。
"""
from __future__ import annotations

import argparse
import re
import struct
from pathlib import Path

BASE_C = 0x9DC00000   # 代码段链接基址
BASE_S = 0x9DBFAC04   # 字符串/数据段链接基址
TABLE_START = 0x323A0
TABLE_END = 0x327C0
STR_KEY = (
    "U-Boot", "Beceem", "tftp", "sf ", "sqload", "bootmngr", "boot_select",
    "ENV0", "ENV1", "stage", "bootargs", "mtdparts", "led_all", "macxvi",
    "ipaddr", "serverip", "bootcmd", "ethaddr", "gBeceemStopBoot",
)


def strings_of(data: bytes, minlen: int = 6):
    return [m.group().decode("ascii") for m in re.finditer(rb"[\x20-\x7e]{%d,}" % minlen, data)]


def sread(data: bytes, va: int, n: int = 70) -> str:
    off = va - BASE_S
    if 0 <= off < len(data):
        return data[off:off + n].split(b"\x00")[0].decode("ascii", "replace")
    return ""


def dump_layout(data: bytes) -> None:
    best = cur = 0
    pos = start = None
    for i, b in enumerate(data):
        if b == 0xFF:
            if cur == 0:
                start = i
            cur += 1
            if cur > best:
                best, pos = cur, start
        else:
            cur = 0
    tail = 0
    for b in reversed(data):
        if b == 0xFF:
            tail += 1
        else:
            break
    print(f"[layout] size={len(data)} longest_0xFF={best}@{'0x%x' % pos if pos is not None else '-'} trailing_0xFF={tail}")


def dump_commands(data: bytes) -> None:
    print("[cmd table @0x%x-0x%x, stride 24, BASE_s=0x%08x]" % (TABLE_START, TABLE_END, BASE_S))
    for q in range(TABLE_START, TABLE_END, 24):
        w = struct.unpack(">6I", data[q:q + 24])
        name = sread(data, w[0], 24)
        usage = sread(data, w[4], 64)
        if not name or not all(c.isalnum() or c in "._-+?=" for c in name):
            continue
        cmd_off = w[3] - BASE_C
        print("  %-12s maxargs=%-2d rep=%d cmd_va=0x%08x (file 0x%x) | %s"
              % (name, w[1], w[2], w[3], cmd_off, usage[:56].replace("\n", " ")))


def dump_strings(data: bytes) -> None:
    print("[key strings]")
    for s in strings_of(data):
        if any(k in s for k in STR_KEY):
            print("   ", repr(s[:130]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", type=Path,
                    default=Path(__file__).parent / "uboot.bin")
    args = ap.parse_args()
    data = args.bin.read_bytes()
    dump_layout(data)
    print()
    dump_strings(data)
    print()
    dump_commands(data)


if __name__ == "__main__":
    main()
