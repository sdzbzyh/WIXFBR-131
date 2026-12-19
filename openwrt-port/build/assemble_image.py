#!/usr/bin/env python3
"""Assemble the stage-1 OpenWrt hybrid image for WIXFBR-131 (U7 base).

Offline image builder only. It never opens a programmer or device.

Composition model (see openwrt-port/README.md):
  * start from the archived U7 rootfs (analysis/rootfs/U7-rootfs.tar.gz),
    i.e. the same tree the validated serial-shell candidate used;
  * add the OpenWrt userland layer (openwrt-port/overlay + built
    jshn/ubus/ubusd/uci, static MIPS32R2 big-endian musl binaries);
  * add the web layer (openwrt-port/web): uBootKit maintenance site +
    CGI backends + LuCI integration files + service scripts, and the
    lighttpd wrapper that relocates the vendor web to :8080 (original
    binary kept as /bin/lighttpd.real; vendor startup command unchanged);
  * optionally overlay an OpenWrt LuCI rootfs slice built in CI
    (--web-slice: uhttpd/rpcd/ucode/luci/lmo + musl runtime);
  * patch /etc/inittab behind an exact-match guard: keep the vendor sysinit
    line first, add the OpenWrt layer line, then the serial ash line;
  * every other vendor file stays byte-identical (inittab and /bin/lighttpd
    are the two documented, deliberate replacements);
  * rebuild SquashFS 4:0 / LZMA1 / 131072-byte blocks / no fragments.
    The region [0x0089d000, 0x00c00000) of U7.bin is verified here to be
    all 0xFF (erased flash), so the filesystem may grow up to 0x00c00000;
    every byte from 0x00c00000 (uboot partition start) to EOF is kept
    identical to the original U7.bin.

Run as root so tar ownership, device nodes, modes and mtimes survive
extraction and are recorded in the SquashFS.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import stat
import struct
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
INITTAB_PATH = "etc/inittab"
ORIGINAL_INITTAB = b"::sysinit:/setup_np.msh\n"
NEW_INITTAB = (
    b"::sysinit:/setup_np.msh\n"
    b"::sysinit:/etc/openwrt.rc\n"
    b"ttyS0::respawn:-/bin/ash\n"
)
PRESERVE_FROM = 0x00C00000
OLD_TAIL_START = 0x0089D000  # U7.bin verified 0xFF from here to PRESERVE_FROM
EXPECTED_IMAGE_BYTES = 16 * 1024 * 1024
EXPECTED_BLOCK_SIZE = 131072
EXPECTED_COMPRESSION_ID = 2  # SquashFS LZMA
OUTPUT_DIR = ROOT / "artifacts" / "openwrt-u7"
OUTPUT_NAME = "U7-openwrt.bin"
FIXED_MTIME = 0  # deterministic metadata for added files
# built binary (relative to the components prefix) -> rootfs path
# (usr/bin/uci is the shell wrapper in overlay/; the real tool is uci-bin)
BINARIES = {
    "bin/jshn": "usr/bin/jshn",
    "bin/ubus": "usr/bin/ubus",
    "bin/uci": "usr/bin/uci-bin",
    "sbin/ubusd": "usr/sbin/ubusd",
    "bin/ubkform": "usr/bin/ubkform",
    "bin/ubkmtd": "usr/bin/ubkmtd",
}
VENDOR_REPLACEMENTS = {"bin/lighttpd"}  # wrapper; original preserved at bin/lighttpd.real


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def squashfs_fields(data: bytes, *, enforce_tail_guard: bool = True) -> dict[str, int]:
    if len(data) < 96 or data[:4] != b"hsqs":
        raise ValueError("filesystem lacks a SquashFS v4 superblock")
    fields = {
        "inodes": int.from_bytes(data[4:8], "little"),
        "mkfs_time": int.from_bytes(data[8:12], "little"),
        "block_size": int.from_bytes(data[12:16], "little"),
        "compression_id": int.from_bytes(data[20:22], "little"),
        "major": int.from_bytes(data[28:30], "little"),
        "minor": int.from_bytes(data[30:32], "little"),
        "bytes_used": int.from_bytes(data[40:48], "little"),
    }
    if (fields["major"], fields["minor"]) != (4, 0):
        raise ValueError(f"expected SquashFS 4:0, got {fields['major']}:{fields['minor']}")
    if fields["compression_id"] != EXPECTED_COMPRESSION_ID:
        raise ValueError(f"expected LZMA compression id 2, got {fields['compression_id']}")
    if fields["block_size"] != EXPECTED_BLOCK_SIZE:
        raise ValueError(f"expected 131072-byte data blocks, got {fields['block_size']}")
    if not (96 <= fields["bytes_used"] <= len(data)):
        raise ValueError("invalid SquashFS bytes_used")
    if enforce_tail_guard and len(data) > PRESERVE_FROM:
        raise ValueError("rebuilt filesystem would overlap the preserved tail at 0x00c00000")
    return fields


def check_elf_mips32_be_static(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 2:
        raise ValueError(f"{path.name}: not an ELF32 big-endian image")
    e_type, e_machine = struct.unpack_from(">HH", data, 16)
    e_flags = struct.unpack_from(">I", data, 36)[0]
    if e_type not in (2, 3):  # ET_EXEC or ET_DYN (static-pie)
        raise ValueError(f"{path.name}: not an executable ELF (e_type={e_type})")
    if e_machine != 8:
        raise ValueError(f"{path.name}: not MIPS")
    if (e_flags & 0x0000F000) != 0x1000:
        raise ValueError(f"{path.name}: not o32 ABI (e_flags={e_flags:#x})")
    if ((e_flags >> 28) & 0xF) != 5:
        raise ValueError(f"{path.name}: not EF_MIPS_ARCH_32/mips32r1 (e_flags={e_flags:#x}) — R1 保守档契约")
    e_phoff = struct.unpack_from(">I", data, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from(">HH", data, 42)
    for index in range(e_phnum):
        p_type = struct.unpack_from(">I", data, e_phoff + index * e_phentsize)[0]
        if p_type == 3:  # PT_INTERP
            raise ValueError(f"{path.name}: dynamically linked (PT_INTERP present); expected static")
    return {"bytes": len(data), "sha256": sha256_bytes(data), "e_flags": f"{e_flags:#x}"}


def validate_archive_members(archive_path: Path) -> None:
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"unsafe rootfs archive member path: {member.name!r}")
            if member.islnk():
                raise ValueError(f"hard-linked rootfs member needs manual handling: {member.name!r}")


def extract_rootfs(archive_path: Path, destination: Path) -> None:
    validate_archive_members(archive_path)
    subprocess.run(
        [
            "tar", "--extract", "--gzip", "--file", str(archive_path),
            "--directory", str(destination), "--numeric-owner", "--same-owner",
            "--same-permissions", "--xattrs", "--acls", "--delay-directory-restore",
        ],
        check=True,
    )


def copy_overlay(overlay_dir: Path, rootfs: Path) -> list[str]:
    added: list[str] = []
    dirs: list[Path] = []
    for source in sorted(overlay_dir.rglob("*")):
        rel = source.relative_to(overlay_dir)
        dest = rootfs / rel
        if source.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            dirs.append(dest)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(source.read_bytes())
        os.chown(dest, 0, 0)
        mode = source.stat().st_mode & 0o777
        if mode & 0o111:
            os.chmod(dest, 0o755)
        else:
            os.chmod(dest, 0o644)
        os.utime(dest, (FIXED_MTIME, FIXED_MTIME))
        added.append(str(rel))
    # Deterministic metadata for overlay directories (new and touched).
    for dest in dirs:
        os.chown(dest, 0, 0)
        os.chmod(dest, 0o755)
        os.utime(dest, (FIXED_MTIME, FIXED_MTIME))
    return added


def snapshot_dirs(rootfs: Path) -> dict[str, tuple[int, int, int, int, int]]:
    snapshot = {}
    for path in rootfs.rglob("*"):
        if path.is_dir() and not path.is_symlink():
            st = path.lstat()
            snapshot[str(path.relative_to(rootfs))] = (
                st.st_uid, st.st_gid, st.st_mode & 0o7777, int(st.st_atime), int(st.st_mtime)
            )
    return snapshot


def restore_dirs(rootfs: Path, snapshot: dict[str, tuple[int, int, int, int, int]]) -> None:
    # Adding files changes parent-directory mtimes; restore every pre-existing
    # vendor directory to its archived metadata so only the intended deltas
    # (new files, /etc/inittab) differ from the U7 archive.
    for rel, (uid, gid, mode, atime, mtime) in snapshot.items():
        path = rootfs / rel
        os.chown(path, uid, gid)
        os.chmod(path, mode)
        os.utime(path, (atime, mtime))


def install_binaries(prefix: Path, rootfs: Path) -> list[str]:
    installed: list[str] = []
    for src_rel, dest_rel in BINARIES.items():
        source = prefix / src_rel
        info = check_elf_mips32_be_static(source)
        dest = rootfs / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(source.read_bytes())
        os.chown(dest, 0, 0)
        os.chmod(dest, 0o755)
        os.utime(dest, (FIXED_MTIME, FIXED_MTIME))
        installed.append(f"{dest_rel} sha256={info['sha256']} bytes={info['bytes']} e_flags={info['e_flags']}")
    return installed


class ExtraFile:
    """A file added by the web layer / CI slice (content-checked, fixed metadata).

    `content` is captured at registration time so validation stays valid even
    when the source was a transient staging directory (CI slice).
    """

    def __init__(self, source: Path, mode: int):
        self.source = source
        self.mode = mode
        self.content = source.read_bytes() if source.is_file() else None


def fixup_env_shebangs(rootfs: Path, extra: dict[str, "ExtraFile"]) -> list[str]:
    """Rewrite `#!/usr/bin/env X` shebangs to `#!/usr/bin/X` (extra 登记项)。

    2026-12-18 实测根因：厂商 busybox 无 env applet（仅 envuidgid），
    `#!/usr/bin/env ucode` 的 /www/cgi-bin/luci 一执行即死、零输出 →
    uhttpd Bad Gateway "The process did not produce any response"。
    只处理 web/slice 新增文件并同步 extra 内容快照，校验才能通过。
    """
    fixed: list[str] = []
    for rel, ef in extra.items():
        data = ef.content if ef.content is not None else ef.source.read_bytes()
        if not data.startswith(b"#!/usr/bin/env "):
            continue
        first, _, rest = data.partition(b"\n")
        interp = first[len(b"#!/usr/bin/env "):].split()
        if len(interp) != 1:
            continue
        new = b"#!/usr/bin/" + interp[0] + b"\n" + rest
        dest = rootfs / rel
        dest.write_bytes(new)
        os.chmod(dest, ef.mode)
        os.utime(dest, (FIXED_MTIME, FIXED_MTIME))
        ef.content = new
        fixed.append(rel)
    return fixed


def install_web_layer(rootfs: Path, web_dir: Path, extra: dict[str, ExtraFile]) -> list[str]:
    """Install the LuCI integration files and service scripts; move the vendor
    lighttpd binary aside and install the port-8080 wrapper in its place
    (original bytes kept at /bin/lighttpd.real).

    2026-12-18 用户决定：/ubootkit/ 独立站点与其 CGI 功能端点为误添加，
    整套不进最终镜像（bootloader 管理由 uBootKit U-Boot 侧 failsafe Web 承担）；
    源码树 web/ubootkit/ 保留作参考。本函数不再安装站点与 CGI。

    Every installed path is registered in `extra` for the rebuilt-tree
    validation. Returns a human-readable summary list.
    """
    added: list[str] = []

    def place(rel: str, src: Path, mode: int) -> None:
        dest = rootfs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
        os.chown(dest, 0, 0)
        os.chmod(dest, mode)
        os.utime(dest, (FIXED_MTIME, FIXED_MTIME))
        extra[rel] = ExtraFile(src, mode)
        added.append(rel)

    # 1) LuCI integration files (menu.d / view js / uci-defaults / config)
    luci_src = web_dir / "luci" / "files"
    for f in sorted(luci_src.rglob("*")):
        if f.is_dir():
            continue
        rel = str(f.relative_to(luci_src))
        mode = 0o755 if f.parent.name == "uci-defaults" or f.stat().st_mode & 0o111 else 0o644
        place(rel, f, mode)

    # 4) service scripts (init.d). /etc/openwrt.rc lives in overlay/ (single source).
    for name in ("uhttpd", "rpcd", "ubusd"):
        place(f"etc/init.d/{name}", web_dir / "services" / "etc" / "init.d" / name, 0o755)

    # 5) lighttpd wrapper: keep the vendor binary (byte-identical) as lighttpd.real,
    #    put the wrapper at the original path (original metadata preserved).
    original = rootfs / "bin/lighttpd"
    if not original.is_file():
        raise ValueError("vendor /bin/lighttpd missing; cannot install the :8080 wrapper")
    real_src = rootfs.parent / "lighttpd.real.bin"
    real_src.write_bytes(original.read_bytes())
    place("bin/lighttpd.real", real_src, 0o755)
    wrapper_src = web_dir / "services" / "bin" / "lighttpd"
    st = original.stat()
    original.write_bytes(wrapper_src.read_bytes())
    os.chown(original, st.st_uid, st.st_gid)
    wrapper_mode = st.st_mode & 0o7777
    if not wrapper_mode & 0o111:
        wrapper_mode = 0o755  # 防御：wrapper 必须可执行（2026-12-17 故障教训）
    os.chmod(original, wrapper_mode)
    os.utime(original, ns=(st.st_atime_ns, st.st_mtime_ns))
    extra["bin/lighttpd"] = ExtraFile(wrapper_src, wrapper_mode)

    return added


def extract_web_slice(rootfs: Path, slice_path: Path, extra: dict[str, ExtraFile],
                      vendor_paths: set[str] | None = None,
                      overlay_dir: Path | None = None) -> list[str]:
    """Extract the CI-built OpenWrt LuCI rootfs slice (paths relative to rootfs
    root: www/luci-static, usr/{bin,sbin,lib,share,libexec}, lib/ld-musl*, ...).
    Metadata is normalized (root:root, exec-bit-derived mode, FIXED_MTIME) and
    every file is registered for validation. /etc/init.d/{uhttpd,rpcd,ubusd},
    /etc/openwrt.rc and /etc/config/ubootkit stay ours (slice must not ship
    conflicting ones; checked here), and no slice member may collide with a
    vendor file (`vendor_paths`) — the web layer is additive only.
    Overlay precedence: a slice member whose relative path also exists in
    `overlay_dir` is skipped entirely (overlay already won via copy_overlay) —
    our overlay carries the LuCI ucode template fixes (boardinfo null-safety,
    sysauth https_port typo); validation checks those paths against the
    overlay content, not the slice."""
    banned = {
        "etc/init.d/uhttpd", "etc/init.d/rpcd", "etc/init.d/ubusd",
        "etc/openwrt.rc", "etc/config/ubootkit", "bin/lighttpd",
        "www/index.html", "www/ubootkit",
    }
    if vendor_paths is None:
        vendor_paths = set()
    overlay_files = (
        {str(p.relative_to(overlay_dir)) for p in overlay_dir.rglob("*") if p.is_file()}
        if overlay_dir is not None else set()
    )
    validate_archive_members(slice_path)
    with tempfile.TemporaryDirectory(prefix="wixfbr-slice-") as tmp:
        tmpdir = Path(tmp)
        extract_rootfs(slice_path, tmpdir)
        installed: list[str] = []
        collisions: list[str] = []
        for f in sorted(tmpdir.rglob("*")):
            rel = str(f.relative_to(tmpdir))
            if f.is_dir():
                continue
            if rel in banned:
                raise ValueError(f"web slice must not contain {rel} (managed by the web layer)")
            if rel in overlay_files:
                continue  # overlay 优先（LuCI 模板修补件等，见 docstring）
            if rel in vendor_paths:
                collisions.append(rel)
                continue
            mode = 0o755 if f.stat().st_mode & 0o111 else 0o644
            dest = rootfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(f.read_bytes())
            os.chown(dest, 0, 0)
            os.chmod(dest, mode)
            os.utime(dest, (FIXED_MTIME, FIXED_MTIME))
            extra[rel] = ExtraFile(f, mode)
            installed.append(rel)
    if collisions:
        raise ValueError(
            "web slice members collide with vendor files (must be relocated in "
            "build_luci_slice.py MOVE_COLLIDE or dropped): " + ", ".join(collisions))
    return installed


def patch_inittab(rootfs: Path) -> None:
    path = rootfs / INITTAB_PATH
    if path.read_bytes() != ORIGINAL_INITTAB:
        raise ValueError("unexpected U7 inittab contents; refusing a blind patch")
    original_stat = path.stat()
    path.write_bytes(NEW_INITTAB)
    os.chown(path, original_stat.st_uid, original_stat.st_gid)
    os.chmod(path, original_stat.st_mode & 0o7777)
    os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))


def require_squashfs_version(version_text: str, tool: str) -> str:
    lines = version_text.strip().splitlines()
    first = lines[0] if lines else "unknown"
    match = re.search(r"version (\d+)\.(\d+)", version_text)
    if not match or (int(match.group(1)), int(match.group(2))) < (4, 7):
        raise ValueError(f"expected squashfs-tools >= 4.7 for {tool}, got: {first}")
    return first


def run_mksquashfs(tool: Path, source: Path, destination: Path, mkfs_time: int) -> tuple[str, str]:
    version = subprocess.run([str(tool), "-version"], check=True, text=True, capture_output=True).stdout
    version_first = require_squashfs_version(version, "mksquashfs")
    command = [
        str(tool), str(source), str(destination), "-noappend", "-comp", "lzma",
        "-b", str(EXPECTED_BLOCK_SIZE), "-no-fragments", "-mkfs-time", str(mkfs_time),
        "-no-progress", "-processors", "1",
    ]
    result = subprocess.run(command, check=True, text=True, capture_output=True)
    return version_first, result.stdout + result.stderr


def validate_rebuilt_rootfs(
    unsquashfs: Path,
    archive_path: Path,
    overlay_dir: Path,
    binary_prefix: Path,
    squashfs_path: Path,
    work_dir: Path,
    extra: dict[str, "ExtraFile"] | None = None,
) -> None:
    extra = extra or {}
    original = work_dir / "source-rootfs"
    rebuilt = work_dir / "rebuilt-rootfs"
    work_dir.mkdir()
    original.mkdir()
    rebuilt.mkdir()
    extract_rootfs(archive_path, original)
    subprocess.run(
        [str(unsquashfs), "-no-progress", "-dest", str(rebuilt), str(squashfs_path)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )

    expected_paths = {str(p.relative_to(original)) for p in original.rglob("*")}
    expected_paths |= {str(p.relative_to(overlay_dir)) for p in overlay_dir.rglob("*")}
    expected_paths |= set(BINARIES.values())
    expected_paths |= set(extra)
    for rel in extra:
        parent = PurePosixPath(rel).parent
        while str(parent) not in (".", ""):
            expected_paths.add(str(parent))
            parent = parent.parent
    actual_paths = {str(p.relative_to(rebuilt)) for p in rebuilt.rglob("*")}
    if actual_paths != expected_paths:
        raise ValueError(
            f"rebuilt rootfs path mismatch: missing={sorted(expected_paths - actual_paths)[:5]}, "
            f"extra={sorted(actual_paths - expected_paths)[:5]}"
        )

    overlay_paths = {str(p.relative_to(overlay_dir)) for p in overlay_dir.rglob("*") if p.is_file()}
    binary_paths = set(BINARIES.values())

    for rel in sorted(expected_paths):
        if rel in binary_paths:
            continue  # validated separately below
        source = original / rel
        result = rebuilt / rel
        if not os.path.lexists(source):
            # newly added path (overlay / web layer / slice)
            out_stat = result.lstat()
            if stat.S_ISDIR(out_stat.st_mode):
                if (out_stat.st_mode & 0o7777) != 0o755 or out_stat.st_uid != 0 or out_stat.st_gid != 0 \
                        or int(out_stat.st_mtime) != FIXED_MTIME:
                    raise ValueError(f"added directory metadata mismatch: {rel}")
                continue
            if rel in extra:
                expect_mode = extra[rel].mode
                expect_bytes = extra[rel].content
                if expect_bytes is None:
                    expect_bytes = extra[rel].source.read_bytes()
            else:
                expect_mode = 0o755 if (overlay_dir / rel).stat().st_mode & 0o111 else 0o644
                expect_bytes = (overlay_dir / rel).read_bytes()
            if (stat.S_IFMT(out_stat.st_mode) != stat.S_IFREG
                    or (out_stat.st_mode & 0o7777) != expect_mode
                    or out_stat.st_uid != 0 or out_stat.st_gid != 0
                    or int(out_stat.st_mtime) != FIXED_MTIME):
                raise ValueError(f"added file metadata mismatch: {rel}")
            if result.read_bytes() != expect_bytes:
                raise ValueError(f"added file content mismatch: {rel}")
            continue
        # vendor path (optionally overlaid): metadata must match the source
        src_stat, out_stat = source.lstat(), result.lstat()
        if (src_stat.st_mode & 0o7777, src_stat.st_uid, src_stat.st_gid, int(src_stat.st_mtime)) != (
            out_stat.st_mode & 0o7777, out_stat.st_uid, out_stat.st_gid, int(out_stat.st_mtime)
        ):
            raise ValueError(f"rebuilt rootfs metadata mismatch: {rel}")
        if source.is_symlink():
            if not result.is_symlink() or os.readlink(source) != os.readlink(result):
                raise ValueError(f"rebuilt rootfs symlink mismatch: {rel}")
        elif source.is_file():
            expected = NEW_INITTAB if rel == INITTAB_PATH else source.read_bytes()
            if rel in extra:
                expected = extra[rel].source.read_bytes()
            if rel in overlay_paths and rel != INITTAB_PATH:
                expected = (overlay_dir / rel).read_bytes()
            if not result.is_file() or result.read_bytes() != expected:
                raise ValueError(f"rebuilt rootfs file mismatch: {rel}")
        elif stat.S_ISCHR(src_stat.st_mode) or stat.S_ISBLK(src_stat.st_mode):
            if (src_stat.st_mode, src_stat.st_rdev) != (out_stat.st_mode, out_stat.st_rdev):
                raise ValueError(f"rebuilt rootfs device node mismatch: {rel}")

    for src_rel, dest_rel in BINARIES.items():
        result = rebuilt / dest_rel
        out_stat = result.lstat()
        source = binary_prefix / src_rel
        if (stat.S_IFMT(out_stat.st_mode) != stat.S_IFREG
                or (out_stat.st_mode & 0o7777) != 0o755
                or out_stat.st_uid != 0 or out_stat.st_gid != 0):
            raise ValueError(f"binary metadata mismatch: {dest_rel}")
        if result.read_bytes() != source.read_bytes():
            raise ValueError(f"binary content mismatch: {dest_rel}")
        check_elf_mips32_be_static(result)


def build(args: argparse.Namespace) -> list[str]:
    source_image_path: Path = args.vendor_image
    archive_path: Path = args.vendor_rootfs
    overlay_dir: Path = args.overlay
    binary_prefix: Path = args.binaries_prefix
    tool: Path = args.mksquashfs
    unpack_tool: Path = args.unsquashfs

    source_image = source_image_path.read_bytes()
    if len(source_image) != EXPECTED_IMAGE_BYTES:
        raise ValueError(f"{source_image_path.name}: expected {EXPECTED_IMAGE_BYTES} bytes, got {len(source_image)}")
    if source_image[:4] != b"hsqs":
        raise ValueError(f"{source_image_path.name}: expected SquashFS at offset 0")
    if any(b != 0xFF for b in source_image[OLD_TAIL_START:PRESERVE_FROM]):
        raise ValueError(
            f"{source_image_path.name}: region [0x{OLD_TAIL_START:x},0x{PRESERVE_FROM:x}) "
            "is not all 0xFF; the free-space assumption no longer holds"
        )
    original_fields = squashfs_fields(source_image, enforce_tail_guard=False)
    if original_fields["bytes_used"] >= PRESERVE_FROM:
        raise ValueError("original SquashFS exceeds the 0x00c00000 fs0 partition boundary")

    binary_infos = {src: check_elf_mips32_be_static(binary_prefix / src) for src in BINARIES}
    extra: dict[str, ExtraFile] = {}

    with tempfile.TemporaryDirectory(prefix="wixfbr-openwrt-web-") as temp_name:
        temp = Path(temp_name)
        rootfs = temp / "rootfs"
        rootfs.mkdir()
        extract_rootfs(archive_path, rootfs)
        vendor_dirs = snapshot_dirs(rootfs)
        added_files = copy_overlay(overlay_dir, rootfs)
        installed = install_binaries(binary_prefix, rootfs)
        # uBootKit U-Boot 载荷落 fs0 根（sqload 载入；--uboot-payload 空/缺省路径不带则跳过）
        payload_rel = "ubkk.bin"
        payload_file: Path | None = args.uboot_payload if args.uboot_payload and args.uboot_payload.is_file() else None
        if payload_file is not None:
            payload = ExtraFile(payload_file, 0o644)
            extra[payload_rel] = payload
            dest = rootfs / payload_rel
            dest.write_bytes(payload.content)
            os.chown(dest, 0, 0)
            os.chmod(dest, 0o644)
            os.utime(dest, (FIXED_MTIME, FIXED_MTIME))
        web_added = install_web_layer(rootfs, args.web_dir, extra)
        slice_added: list[str] = []
        if args.web_slice:
            with tarfile.open(archive_path) as tar:
                vendor_members = {
                    m.name.lstrip("./") for m in tar.getmembers()
                    if m.isfile() or m.issym()
                }
            slice_added = extract_web_slice(rootfs, args.web_slice, extra,
                                           vendor_paths=vendor_members,
                                           overlay_dir=args.overlay)
        patch_inittab(rootfs)
        # 厂商 busybox 无 env applet：统一改写 #!/usr/bin/env X → #!/usr/bin/X
        shebang_fixed = fixup_env_shebangs(rootfs, extra)
        # normalize directories created by the web layer / slice (vendor dirs stay archived)
        for path in rootfs.rglob("*"):
            rel = str(path.relative_to(rootfs))
            if path.is_dir() and not path.is_symlink() and rel not in vendor_dirs:
                os.chown(path, 0, 0)
                os.chmod(path, 0o755)
                os.utime(path, (FIXED_MTIME, FIXED_MTIME))
        restore_dirs(rootfs, vendor_dirs)

        squashfs_path = temp / "U7-openwrt.squashfs"
        tool_version, _log = run_mksquashfs(tool, rootfs, squashfs_path, original_fields["mkfs_time"])
        rebuilt = squashfs_path.read_bytes()
        new_fields = squashfs_fields(rebuilt)
        if new_fields["bytes_used"] < original_fields["bytes_used"]:
            raise ValueError("rebuilt SquashFS is smaller than the original; stale bytes would remain in the gap")
        if new_fields["bytes_used"] > PRESERVE_FROM:
            raise ValueError("SquashFS metadata exceeds the 0x00c00000 fs0 partition boundary")
        validate_rebuilt_rootfs(
            unpack_tool, archive_path, overlay_dir, binary_prefix, squashfs_path,
            temp / "validation", extra,
        )

        image = bytearray(source_image)
        image[: len(rebuilt)] = rebuilt
        if image[len(rebuilt):] != source_image[len(rebuilt):]:
            raise AssertionError("bytes after rebuilt SquashFS changed unexpectedly")
        if image[PRESERVE_FROM:] != source_image[PRESERVE_FROM:]:
            raise AssertionError("bytes at/after 0x00c00000 changed unexpectedly")

        args.output_dir.mkdir(parents=True, exist_ok=True)
        output_path = args.output_dir / OUTPUT_NAME
        output_path.write_bytes(image)

        manifest = [
            "# OpenWrt hybrid image build v3 (U7 base, WIXFBR-131)",
            "# OpenWrt userland + web layer (zh LuCI via uhttpd :80; the vendor web is",
            "# relocated to :8080 via the /bin/lighttpd wrapper). The /ubootkit/ site and",
            "# its CGI endpoints are deliberately NOT shipped (2026-12-18 user decision:",
            "# they were a mistaken addition; bootloader management lives on the",
            "# uBootKit U-Boot side). Candidate image only; no hardware writes or",
            "# boot tests were performed here. Rootfs deltas vs the U7 archive:",
            "#   added openwrt-port/overlay + openwrt-port/web files, added static",
            "#   MIPS32R1 BE binaries (jshn/ubus/ubusd/uci-bin/ubkform/ubkmtd; R1 保守档),",
            "#   /etc/inittab patched (vendor sysinit first, then /etc/openwrt.rc, then",
            "#   the ttyS0 serial ash line), /bin/lighttpd replaced by the :8080 wrapper",
            "#   (original kept at /bin/lighttpd.real), plus the CI OpenWrt LuCI slice",
            "#   when --web-slice was given. #!/usr/bin/env shebangs rewritten to direct",
            "#   interpreter paths (vendor busybox has no env applet). Every other",
            "#   vendor file is byte-identical.",
            "",
            f"[{OUTPUT_NAME}]",
            f"source_image={source_image_path.name}",
            f"source_sha256={sha256_bytes(source_image)}",
            f"source_rootfs_archive={archive_path.name}",
            f"source_rootfs_sha256={sha256_file(archive_path)}",
            f"output_image={output_path.name}",
            f"output_sha256={sha256_bytes(image)}",
            f"image_bytes={len(image)}",
            f"build_tag={args.build_tag}",
            f"web_slice={args.web_slice.name if args.web_slice else 'none'}",
            f"web_slice_files={len(slice_added)}",
            f"mksquashfs={tool_version}",
            f"original_squashfs_bytes_used={original_fields['bytes_used']}",
            f"rebuilt_squashfs_file_bytes={len(rebuilt)}",
            f"rebuilt_squashfs_bytes_used={new_fields['bytes_used']}",
            f"rebuilt_squashfs_inode_count={new_fields['inodes']}",
            f"overlay_range=[0x00000000,0x{len(rebuilt):08x})",
            f"free_region_verified=0x{OLD_TAIL_START:08x}-0x{PRESERVE_FROM:08x} is 0xFF in source",
            f"preserved_0xc00000_to_eof_sha256={sha256_bytes(bytes(image[PRESERVE_FROM:]))}",
            f"inittab_bytes={len(NEW_INITTAB)}",
            f"inittab_sha256={sha256_bytes(NEW_INITTAB)}",
            f"openwrt_overlay_files={len(added_files)}",
            f"openwrt_overlay_sha256={sha256_bytes(''.join(added_files).encode())}",
            f"web_layer_files={len(web_added)}",
            f"shebang_env_fixes={len(shebang_fixed)}",
            "ubootkit_site=not_shipped",
            f"uboot_payload={payload_rel if payload_file is not None else 'none'}",
            f"uboot_payload_bytes={len(extra[payload_rel].content) if payload_file is not None else 0}",
            f"uboot_payload_sha256={sha256_bytes(extra[payload_rel].content) if payload_file is not None else 'none'}",
            "uboot_payload_load_hint=sqload 0x0 ubkk.bin 0x9E000000; go 0x9E000000  (sqload 三参 [flash][path][mem]; go 须显式地址=实机勘误 2026-12-18; 厂商 uboot 分区保持原版)",
            "binaries:",
        ]
        manifest.extend(f"  {entry}" for entry in installed)
        manifest.extend(
            [
                "component_pins:",
                "  json-c=51c007087ff0b86f228be5ef918fac6542f7b7c2",
                "  libubox=859f7dc923ed3bc9c4f33f8acbd4487fcf1d0bf7",
                "  ubus=faa929a7e720815e972768ce1bb04c4e572a1332",
                "  uci=74f6277aabffc943d026f406df57c22595134c42",
                "  toolchain=zig-cc mips-linux-musleabi mips32(R1)+soft_float static-musl（R1 保守档）",
                "validation=valid SquashFS 4:0, LZMA, block size 131072, no fragments;",
                "  rebuilt tree == U7 archive + overlay + web layer + binaries with only",
                "  /etc/inittab and /bin/lighttpd changed among vendor files; added files",
                "  content-checked; added binaries verified ELF32 BE MIPS o32 mips32r1",
                "  static; 0x89d000-0xc00000 verified 0xFF in source; tail from",
                "  0x00c00000 to EOF identical to source",
                "hardware_write_performed=no",
                "",
            ]
        )
        (args.output_dir / "image-manifest.txt").write_text("\n".join(manifest), encoding="utf-8")

    return [
        f"wrote {output_path}",
        f"rebuilt squashfs: {len(rebuilt)} bytes ({new_fields['bytes_used']} used), "
        f"{new_fields['inodes']} inodes",
        f"added overlay files: {len(added_files)}, web layer files: {len(web_added)}, "
        f"slice files: {len(slice_added)}, binaries: {len(installed)}",
    ]


def main() -> None:
    build_dir = Path(os.environ.get("WIXFBR_BUILD_DIR", Path.home() / "wixfbr-build"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mksquashfs", type=Path, default=build_dir / "host/bin/mksquashfs")
    parser.add_argument("--unsquashfs", type=Path, default=build_dir / "host/bin/unsquashfs")
    parser.add_argument("--vendor-image", type=Path, default=ROOT / "U7.bin")
    parser.add_argument("--vendor-rootfs", type=Path, default=ROOT / "analysis/rootfs/U7-rootfs.tar.gz")
    parser.add_argument("--overlay", type=Path, default=ROOT / "openwrt-port/overlay")
    parser.add_argument("--binaries-prefix", type=Path, default=build_dir / "target/usr")
    parser.add_argument("--web-dir", type=Path, default=ROOT / "openwrt-port/web")
    parser.add_argument("--web-slice", type=Path, default=None,
                        help="CI-built OpenWrt LuCI rootfs slice tar.gz (optional)")
    parser.add_argument("--uboot-payload", type=Path,
                        default=ROOT / "openwrt-port/uboot-payload/build/ubkk.bin",
                        help="uBootKit U-Boot payload (ubkk.bin) to ship at fs0 root "
                             "(sqload 载荷; 可传空路径禁用)")
    parser.add_argument("--build-tag", default="local")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    if os.geteuid() != 0:
        raise SystemExit("Run as root (e.g. sudo) to preserve ownership, device nodes and modes; offline only.")
    for required in (args.mksquashfs, args.unsquashfs):
        if not required.is_file():
            raise SystemExit(f"tool not found: {required} (run openwrt-port/build/build_host_tools.sh)")
    for required in (args.vendor_image, args.vendor_rootfs, args.overlay):
        if not required.exists():
            raise SystemExit(f"input not found: {required}")
    unpack_version = subprocess.run(
        [str(args.unsquashfs), "-version"], check=False, text=True, capture_output=True
    )
    version_text = unpack_version.stdout + unpack_version.stderr
    require_squashfs_version(version_text, "unsquashfs")

    for line in build(args):
        print(line)


if __name__ == "__main__":
    main()
