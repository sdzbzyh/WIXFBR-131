#!/usr/bin/env python3
"""Build patched copies of the programmer-read U7/U9 images with serial ash enabled.

This is an offline image builder only. It never opens a programmer or device.
The build aborts if the rebuilt SquashFS reaches the observed 0x00c00000 tail
region, and preserves every source-image byte after the rebuilt filesystem.
Run as root so tar ownership, device nodes, modes and mtimes survive extraction.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import stat
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ("U7", "U9")
INITTAB_PATH = "etc/inittab"
ORIGINAL_INITTAB = b"::sysinit:/setup_np.msh\n"
SHELL_INITTAB = ORIGINAL_INITTAB + b"ttyS0::respawn:-/bin/ash\n"
PRESERVE_FROM = 0x00C00000
EXPECTED_IMAGE_BYTES = 16 * 1024 * 1024
EXPECTED_BLOCK_SIZE = 131072
EXPECTED_COMPRESSION_ID = 2  # SquashFS LZMA
OUTPUT_DIR = ROOT / "artifacts" / "serial-shell"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def squashfs_fields(data: bytes, *, enforce_tail_guard: bool = True) -> dict[str, int]:
    if len(data) < 96 or data[:4] != b"hsqs":
        raise ValueError("rebuilt filesystem lacks a SquashFS v4 superblock")
    fields = {
        "inodes": int.from_bytes(data[4:8], "little"),
        "compression_id": int.from_bytes(data[20:22], "little"),
        "major": int.from_bytes(data[28:30], "little"),
        "minor": int.from_bytes(data[30:32], "little"),
        "block_size": int.from_bytes(data[12:16], "little"),
        "mkfs_time": int.from_bytes(data[8:12], "little"),
        "bytes_used": int.from_bytes(data[40:48], "little"),
    }
    if (fields["major"], fields["minor"]) != (4, 0):
        raise ValueError(f"expected SquashFS 4:0, got {fields['major']}:{fields['minor']}")
    if fields["compression_id"] != EXPECTED_COMPRESSION_ID:
        raise ValueError(f"expected LZMA compression id 2, got {fields['compression_id']}")
    if fields["block_size"] != EXPECTED_BLOCK_SIZE:
        raise ValueError(f"expected 131072-byte data blocks, got {fields['block_size']}")
    if not (96 <= fields["bytes_used"] <= len(data)):
        raise ValueError("invalid SquashFS bytes_used in rebuilt filesystem")
    if enforce_tail_guard and len(data) > PRESERVE_FROM:
        raise ValueError("rebuilt filesystem would overlap the preserved image tail at 0x00c00000")
    return fields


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


def patch_inittab(rootfs: Path) -> None:
    current = (rootfs / INITTAB_PATH).read_bytes()
    shell_template = (rootfs / "etc/inittab_shell").read_bytes()
    if current != ORIGINAL_INITTAB or shell_template != SHELL_INITTAB:
        raise ValueError("unexpected U7/U9 inittab contents; refusing a blind patch")
    path = rootfs / INITTAB_PATH
    original_stat = path.stat()
    path.write_bytes(SHELL_INITTAB)
    os.chown(path, original_stat.st_uid, original_stat.st_gid)
    os.chmod(path, original_stat.st_mode & 0o7777)
    os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))


def validate_rebuilt_rootfs(unsquashfs: Path, archive_path: Path, squashfs_path: Path, work_dir: Path) -> None:
    original = work_dir / "source-rootfs"
    extracted = work_dir / "rebuilt-rootfs"
    work_dir.mkdir()
    original.mkdir()
    extracted.mkdir()
    extract_rootfs(archive_path, original)
    subprocess.run(
        [str(unsquashfs), "-no-progress", "-dest", str(extracted), str(squashfs_path)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )
    expected_paths = {str(p.relative_to(original)) for p in original.rglob("*")}
    actual_paths = {str(p.relative_to(extracted)) for p in extracted.rglob("*")}
    if actual_paths != expected_paths:
        raise ValueError(f"rebuilt rootfs path mismatch: missing={sorted(expected_paths-actual_paths)[:5]}, extra={sorted(actual_paths-expected_paths)[:5]}")
    for rel in sorted(expected_paths):
        source = original / rel
        result = extracted / rel
        src_stat, out_stat = source.lstat(), result.lstat()
        if (src_stat.st_mode & 0o7777, src_stat.st_uid, src_stat.st_gid, int(src_stat.st_mtime)) != (out_stat.st_mode & 0o7777, out_stat.st_uid, out_stat.st_gid, int(out_stat.st_mtime)):
            raise ValueError(f"rebuilt rootfs metadata mismatch: {rel}")
        if source.is_symlink():
            if not result.is_symlink() or os.readlink(source) != os.readlink(result):
                raise ValueError(f"rebuilt rootfs symlink mismatch: {rel}")
        elif source.is_file():
            expected = SHELL_INITTAB if rel == INITTAB_PATH else source.read_bytes()
            if not result.is_file() or result.read_bytes() != expected:
                raise ValueError(f"rebuilt rootfs file mismatch: {rel}")
        elif stat.S_ISCHR(src_stat.st_mode) or stat.S_ISBLK(src_stat.st_mode):
            if (src_stat.st_mode, src_stat.st_rdev) != (out_stat.st_mode, out_stat.st_rdev):
                raise ValueError(f"rebuilt rootfs device node mismatch: {rel}")


def run_mksquashfs(tool: Path, source: Path, destination: Path, mkfs_time: int) -> tuple[str, str]:
    version = subprocess.run([str(tool), "-version"], check=True, text=True, capture_output=True).stdout
    if "version 4.7.5" not in version:
        raise ValueError(f"expected mksquashfs 4.7.5, got: {version.splitlines()[0] if version else 'unknown'}")
    command = [
        str(tool), str(source), str(destination), "-noappend", "-comp", "lzma",
        "-b", str(EXPECTED_BLOCK_SIZE), "-no-fragments", "-mkfs-time", str(mkfs_time),
        "-no-progress", "-processors", "1",
    ]
    result = subprocess.run(command, check=True, text=True, capture_output=True)
    return version.splitlines()[0], result.stdout + result.stderr


def build_one(release: str, mksquashfs: Path, unsquashfs: Path, output_dir: Path) -> list[str]:
    source_image_path = ROOT / f"{release}.bin"
    archive_path = ROOT / "analysis/rootfs" / f"{release}-rootfs.tar.gz"
    source_image = source_image_path.read_bytes()
    if len(source_image) != EXPECTED_IMAGE_BYTES:
        raise ValueError(f"{source_image_path.name}: expected {EXPECTED_IMAGE_BYTES} bytes, got {len(source_image)}")
    if source_image[:4] != b"hsqs":
        raise ValueError(f"{source_image_path.name}: expected SquashFS at offset 0")
    original_fields = squashfs_fields(source_image, enforce_tail_guard=False)
    if original_fields["bytes_used"] >= PRESERVE_FROM:
        raise ValueError(f"{release}: original SquashFS exceeds conservative 0x00c00000 guard")

    with tempfile.TemporaryDirectory(prefix=f"wixfbr-{release.lower()}-shell-") as temp_name:
        temp = Path(temp_name)
        rootfs = temp / "rootfs"
        rootfs.mkdir()
        extract_rootfs(archive_path, rootfs)
        patch_inittab(rootfs)
        squashfs_path = temp / f"{release}-shell.squashfs"
        tool_version, _build_log = run_mksquashfs(mksquashfs, rootfs, squashfs_path, original_fields["mkfs_time"])
        rebuilt = squashfs_path.read_bytes()
        validate_rebuilt_rootfs(unsquashfs, archive_path, squashfs_path, temp / "validation")
        new_fields = squashfs_fields(rebuilt)
        if new_fields["inodes"] != original_fields["inodes"]:
            raise ValueError(f"{release}: inode count changed unexpectedly")
        if new_fields["bytes_used"] > PRESERVE_FROM:
            raise ValueError(f"{release}: SquashFS metadata exceeds preserved-tail boundary")
        if rebuilt[40:48] != new_fields["bytes_used"].to_bytes(8, "little"):
            raise AssertionError("internal SquashFS size check failed")

        image = bytearray(source_image)
        image[: len(rebuilt)] = rebuilt
        if image[len(rebuilt) :] != source_image[len(rebuilt) :]:
            raise AssertionError("bytes after rebuilt SquashFS changed unexpectedly")
        if image[PRESERVE_FROM:] != source_image[PRESERVE_FROM:]:
            raise AssertionError("bytes at/after 0x00c00000 changed unexpectedly")

        output_path = output_dir / f"{release}-programmer-read-shell.bin"
        output_path.write_bytes(image)
        lines = [
            f"[{release}]",
            f"source_image={source_image_path.name}",
            f"source_sha256={sha256(source_image)}",
            f"output_image={output_path.name}",
            f"output_sha256={sha256(image)}",
            f"image_bytes={len(image)}",
            f"mksquashfs={tool_version}",
            f"original_squashfs_bytes_used={original_fields['bytes_used']}",
            f"rebuilt_squashfs_file_bytes={len(rebuilt)}",
            f"rebuilt_squashfs_bytes_used={new_fields['bytes_used']}",
            f"rebuilt_squashfs_inode_count={new_fields['inodes']}",
            f"overlay_range=[0x00000000,0x{len(rebuilt):08x})",
            f"preserved_tail_start=0x{len(rebuilt):08x}",
            f"preserved_0xc00000_to_eof_sha256={sha256(bytes(image[PRESERVE_FROM:]))}",
            f"inittab_bytes={len(SHELL_INITTAB)}",
            f"inittab_sha256={sha256(SHELL_INITTAB)}",
            "validation=valid SquashFS 4:0, LZMA, block size 131072; original inode count preserved",
            "hardware_write_performed=no",
            "",
        ]
        return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mksquashfs", type=Path, required=True, help="SquashFS-tools 4.7.5 mksquashfs with LZMA1 support")
    parser.add_argument("--unsquashfs", type=Path, required=True, help="Matching SquashFS-tools 4.7.5 unsquashfs")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("Run as root to preserve tar ownership, device nodes and modes; this script is offline only.")
    tool, unpack_tool = args.mksquashfs.resolve(), args.unsquashfs.resolve()
    if not tool.is_file():
        raise SystemExit(f"mksquashfs not found: {tool}")
    if not unpack_tool.is_file():
        raise SystemExit(f"unsquashfs not found: {unpack_tool}")
    unpack_version_result = subprocess.run([str(unpack_tool), "-version"], check=False, text=True, capture_output=True)
    unpack_version = unpack_version_result.stdout + unpack_version_result.stderr
    if "unsquashfs version 4.7.5" not in unpack_version:
        raise SystemExit(f"expected unsquashfs 4.7.5, got: {unpack_version.splitlines()[0] if unpack_version else 'unknown'}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Offline serial-shell patched programmer-read image build",
        "# Candidate images only; no hardware writes or boot tests were performed.",
        "# Patch: add ttyS0::respawn:-/bin/ash to /etc/inittab (direct unauthenticated root shell).",
        "# Each image is rebuilt from its own rootfs archive and retains original bytes after the rebuilt SquashFS.",
        "# User confirms U7 is main/current and U9 is backup; physical flash mapping is not independently confirmed.",
        "",
    ]
    for release in RELEASES:
        lines.extend(build_one(release, tool, unpack_tool, args.output_dir))
    (args.output_dir / "image-manifest.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote two offline candidate images and image-manifest.txt in {args.output_dir}")
    for release in RELEASES:
        print(f"  {release}: {args.output_dir / f'{release}-programmer-read-shell.bin'}")


if __name__ == "__main__":
    main()
