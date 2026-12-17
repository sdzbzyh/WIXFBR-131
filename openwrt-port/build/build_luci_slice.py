#!/usr/bin/env python3
"""从 OpenWrt 构建产物（ImageBuilder/SDK 的 rootfs）提取 LuCI Web 栈切片。

用法：
    python3 build_luci_slice.py --rootfs <解包的 rootfs 目录> --out <rootfs-slice.tar.gz>

切片内容（路径保持 rootfs 相对布局，供 assemble_image.py --web-slice 合入）：
  uhttpd/rpcd/ucode 可执行与插件、luci 静态资源与 menu/acl、.lmo 翻译、
  musl 运行时（ld-musl*/libc.so）与依赖库。

规则：
  * /etc 一律不取（配置与 init 脚本由 openwrt-port/web 层提供）；
  * /www/index.html 不取（web 层提供跳转页）；/bin/lighttpd 不取；
  * 与厂商根文件系统可能重名的 libgcc_s.so.1 迁至 usr/lib/owrt-libs/；
  * 其余库文件保持原路径（运行时 LD_LIBRARY_PATH 已含 /usr/lib/owrt-libs）。
"""
from __future__ import annotations

import argparse
import os
import stat
import tarfile
import tempfile
from pathlib import Path

KEEP_DIRS = (
    "usr/lib/uhttpd",
    "usr/libexec/rpcd",
    "usr/libexec",
    "usr/lib/rpcd",
    "usr/lib/ucode",
    "usr/share/ucode",
    "usr/share/luci",
    "usr/share/rpcd",
    "www/luci-static",
)
KEEP_FILES = (
    "usr/sbin/uhttpd",
    "sbin/uhttpd",
    "usr/sbin/rpcd",
    "sbin/rpcd",
    "usr/bin/ucode",
    "bin/ucode",
    "usr/bin/lua",  # 旧式 luci 兼容（若存在）
    "www/cgi-bin/luci",
)
KEEP_SUFFIX = (".lmo", ".uc", ".json", ".js", ".css", ".woff2", ".woff", ".ttf", ".png", ".svg", ".gif")
MOVE_COLLIDE = {"libgcc_s.so.1": "usr/lib/owrt-libs/libgcc_s.so.1"}
BANNED_PREFIX = ("etc/", "bin/lighttpd", "www/index.html", "www/cgi-bin/ubk", "www/ubootkit")


def want(rel: str, is_file: bool) -> bool:
    if rel.startswith(BANNED_PREFIX):
        return False
    if rel in KEEP_FILES:
        return True
    if any(rel.startswith(d + "/") for d in KEEP_DIRS):
        return True
    if rel.startswith(("lib/", "usr/lib/")) and is_file:
        base = rel.rsplit("/", 1)[-1]
        if base.startswith(("ld-musl", "libc.so", "libm.so", "libdl.so", "libpthread.so",
                            "librt.so", "libutil.so", "libcrypt.so", "libgcc_s.so")):
            return True
        if ".so" in base:
            return True
    if is_file and rel.endswith(".lmo"):
        return True
    if is_file and rel.endswith(KEEP_SUFFIX) and rel.startswith(("usr/share/luci", "www/luci-static", "usr/share/ucode")):
        return True
    return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rootfs", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    root: Path = args.rootfs

    with tempfile.TemporaryDirectory(prefix="wixfbr-slice-") as tmp:
        stage = Path(tmp)
        count = 0
        for f in sorted(root.rglob("*")):
            if not f.is_file() and not f.is_symlink():
                continue
            rel = str(f.relative_to(root))
            if not want(rel, True):
                continue
            dest_rel = MOVE_COLLIDE.get(rel, rel)
            dest = stage / dest_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if f.is_symlink():
                dest.symlink_to(os.readlink(f))
            else:
                dest.write_bytes(f.read_bytes())
            count += 1
        if count < 30:
            raise SystemExit(f"slice too small ({count} files) — wrong rootfs?")
        uhttpd = stage / "usr/sbin/uhttpd"
        if not uhttpd.is_file():
            raise SystemExit("uhttpd missing from slice")
        luci = stage / "www/cgi-bin/luci"
        if not luci.exists():
            raise SystemExit("www/cgi-bin/luci missing from slice")
        lmos = list(stage.rglob("*.lmo"))
        if not lmos:
            print("warning: no .lmo translations found in rootfs")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(args.out, "w:gz") as tar:
            for f in sorted(stage.rglob("*")):
                arcname = str(f.relative_to(stage))
                tar.add(f, arcname=arcname, recursive=False)
        print(f"slice: {count} files, {len(lmos)} lmo -> {args.out}")


if __name__ == "__main__":
    main()
