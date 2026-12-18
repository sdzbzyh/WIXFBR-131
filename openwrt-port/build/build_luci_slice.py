#!/usr/bin/env python3
"""从 OpenWrt 构建产物（ImageBuilder/SDK 的 rootfs）提取 LuCI Web 栈切片。

用法：
    python3 build_luci_slice.py --rootfs <解包的 rootfs 目录> --out <rootfs-slice.tar.gz> \
        [--vendor-archive analysis/rootfs/U7-rootfs.tar.gz]

切片内容（路径保持 rootfs 相对布局，供 assemble_image.py --web-slice 合入）：
  uhttpd/rpcd/ucode 可执行与插件、luci 静态资源与 menu/acl、.lmo 翻译（任意路径）、
  musl 运行时（ld-musl*/libc.so）与依赖库。

规则：
  * /etc 一律不取（配置与 init 脚本由 openwrt-port/web 层提供）；
  * /www/index.html 不取（web 层提供跳转页）；/bin/lighttpd 不取；
  * 与厂商根文件系统同名的库（如 libgcc_s、libz）整族迁至 usr/lib/owrt-libs/
    （含同族符号链接，保持闭合；运行时 LD_LIBRARY_PATH 已把该目录排最前）；
  * 其余库文件保持原路径。
"""
from __future__ import annotations

import argparse
import os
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
# 显式迁移表（其余冲突族由 --vendor-archive 自动迁移）
MOVE_COLLIDE = {
    "lib/libgcc_s.so.1": "usr/lib/owrt-libs/libgcc_s.so.1",
    "usr/lib/libgcc_s.so.1": "usr/lib/owrt-libs/libgcc_s.so.1",
    "lib/libgcc_s.so.1.0": "usr/lib/owrt-libs/libgcc_s.so.1",
    # 2026-12-17：rpcd 插件策展——iwinfo（会探测本机不存在的 nl80211）与 rrdns
    # 先行隔离到 rpcd-optional/（rpcd 只加载 /usr/lib/rpcd/）。LuCI 最小集
    # file/ucode/luci 保留；rpcd 稳定后可逐一放回。
    "usr/lib/rpcd/iwinfo.so": "usr/lib/rpcd-optional/iwinfo.so",
    "usr/lib/rpcd/rrdns.so": "usr/lib/rpcd-optional/rrdns.so",
}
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


def family_stem(base: str) -> str:
    """'libz.so.1' -> 'libz'；用于把同族 .so/符号链接一起迁移，保持链接闭合。"""
    return base.split(".so")[0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rootfs", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--vendor-archive", type=Path, default=None,
                    help="厂商 rootfs tar.gz（如 analysis/rootfs/U7-rootfs.tar.gz）；"
                         "与其同名的库整族迁往 usr/lib/owrt-libs/")
    ap.add_argument("--min-files", type=int, default=30,
                    help="切片最小文件数护栏（默认 30；测试用小样本可调低）")
    args = ap.parse_args()
    root: Path = args.rootfs

    vendor_members: set[str] = set()
    if args.vendor_archive and args.vendor_archive.is_file():
        with tarfile.open(args.vendor_archive) as tar:
            vendor_members = {
                m.name.lstrip("./") for m in tar.getmembers()
                if m.isfile() or m.issym()
            }

    with tempfile.TemporaryDirectory(prefix="wixfbr-slice-") as tmp:
        stage = Path(tmp)
        count = 0
        reloc = 0
        # 第一遍：确定需要迁移的“族”（冲突文件的族干）
        reloc_stems: set[str] = set()
        for f in sorted(root.rglob("*")):
            if not (f.is_file() or f.is_symlink()):
                continue
            rel = str(f.relative_to(root))
            if not want(rel, True):
                continue
            if rel in MOVE_COLLIDE or rel in vendor_members:
                reloc_stems.add(family_stem(rel.rsplit("/", 1)[-1]))
        for f in sorted(root.rglob("*")):
            if not (f.is_file() or f.is_symlink()):
                continue
            rel = str(f.relative_to(root))
            if not want(rel, True):
                continue
            base = rel.rsplit("/", 1)[-1]
            dest_rel = MOVE_COLLIDE.get(rel)
            if dest_rel is None:
                if rel in vendor_members or (
                        rel.startswith(("lib/", "usr/lib/")) and family_stem(base) in reloc_stems):
                    dest_rel = "usr/lib/owrt-libs/" + base
                else:
                    dest_rel = rel
            if dest_rel != rel:
                reloc += 1
            dest = stage / dest_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if f.is_symlink():
                dest.symlink_to(os.readlink(f))
            else:
                dest.write_bytes(f.read_bytes())
                # 保留源文件权限位（write_bytes 默认 0644 会丢掉可执行位——
                # 2026-12-17 实机故障根因：uhttpd/rpcd/ucode/cgi 变 0644 全部无法启动）
                os.chmod(dest, f.stat().st_mode & 0o7777)
            count += 1
        # shebang 归一：#!/usr/bin/env X → #!/usr/bin/X
        # （厂商 busybox 无 env applet——2026-12-18 /cgi-bin/luci 零输出根因）
        env_fixed = 0
        for f in sorted(stage.rglob("*")):
            if f.is_symlink() or not f.is_file():
                continue
            data = f.read_bytes()
            if not data.startswith(b"#!/usr/bin/env "):
                continue
            first, _, rest = data.partition(b"\n")
            interp = first[len(b"#!/usr/bin/env "):].split()
            if len(interp) != 1:
                continue
            f.write_bytes(b"#!/usr/bin/" + interp[0] + b"\n" + rest)
            env_fixed += 1
        # 归一化：ELF 可执行与 shebang 脚本必须有执行位；目录 0755
        for f in sorted(stage.rglob("*")):
            if f.is_symlink():
                continue
            if f.is_dir():
                os.chmod(f, 0o755)
                continue
            if not f.is_file():
                continue
            mode = f.stat().st_mode & 0o7777
            head = f.read_bytes()[:2] if f.stat().st_size >= 2 else b""
            if head == b"#!" or head == b"\x7fE":
                if mode != 0o755:
                    os.chmod(f, 0o755)
            elif mode not in (0o644, 0o755):
                os.chmod(f, 0o644 if not (mode & 0o111) else 0o755)
        # 自检：服务端二进制/脚本必须可执行（防止再次回归）
        must_exec = [
            "usr/sbin/uhttpd", "sbin/rpcd", "usr/bin/ucode", "usr/libexec/cgi-io",
            "www/cgi-bin/luci",
        ]
        for rel in must_exec:
            p = stage / rel
            if p.is_file() and not (p.stat().st_mode & 0o111):
                raise SystemExit(f"slice self-check failed: {rel} not executable")
        for f in sorted(stage.rglob("*")):
            if f.is_file() and not f.is_symlink():
                rel = str(f.relative_to(stage))
                if rel.startswith(("bin/", "sbin/", "usr/bin/", "usr/sbin/", "usr/libexec/")) \
                        and not (f.stat().st_mode & 0o111):
                    raise SystemExit(f"slice self-check failed: {rel} not executable")
        if count < args.min_files:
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
        print(f"slice: {count} files, {len(lmos)} lmo, {reloc} relocated, {env_fixed} env-shebang fixed -> {args.out}")


if __name__ == "__main__":
    main()
