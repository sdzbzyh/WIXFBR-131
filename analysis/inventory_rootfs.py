#!/usr/bin/env python3
"""Inventory and compare the committed U7/U9 rootfs tarballs, read-only."""
from __future__ import annotations

import hashlib
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = {name: ROOT / "analysis" / "rootfs" / f"{name}-rootfs.tar.gz" for name in ("U7", "U9")}

MACHINES = {
    3: "x86", 8: "MIPS", 20: "PowerPC", 40: "ARM", 62: "x86-64",
    183: "AArch64", 243: "RISC-V",
}
MAGICS = [
    (b"\x7fELF", "ELF"), (b"hsqs", "SquashFS LE"), (b"sqsh", "SquashFS BE"),
    (b"\x19\x85", "JFFS2 BE"), (b"\x85\x19", "JFFS2 LE"),
    (b"\x27\x05\x19\x56", "U-Boot legacy image"),
    (b"\x1f\x8b", "gzip"), (b"%PDF-", "PDF"), (b"\xff\xd8\xff", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "PNG"),
]


def sha256_stream(stream) -> str:
    digest = hashlib.sha256()
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    return digest.hexdigest()


def classify(member: tarfile.TarInfo, stream) -> dict:
    head = stream.read(64) if stream is not None else b""
    result = {"kind": "other"}
    for magic, label in MAGICS:
        if head.startswith(magic):
            result = {"kind": label}
            break
    if head.startswith(b"#!"):
        result = {"kind": "script", "shebang": head.splitlines()[0].decode("ascii", "replace")}
    if head.startswith(b"\x7fELF") and len(head) >= 52:
        endian_code = head[5]
        endian = "little" if endian_code == 1 else "big" if endian_code == 2 else "unknown"
        byteorder = "little" if endian == "little" else "big"
        machine = int.from_bytes(head[18:20], byteorder) if endian != "unknown" else -1
        elf_class = {1: 32, 2: 64}.get(head[4], None)
        result = {
            "kind": "ELF", "class_bits": elf_class, "endian": endian,
            "machine_id": machine, "machine": MACHINES.get(machine, f"unknown({machine})"),
            "type_id": int.from_bytes(head[16:18], byteorder) if endian != "unknown" else None,
            "entry": f"0x{int.from_bytes(head[24:28], byteorder):08x}" if endian != "unknown" and elf_class == 32 else None,
            "osabi": head[7],
        }
    return result


def inventory(name: str) -> dict:
    archive = ARCHIVES[name]
    entries = {}
    counts = {}
    total_regular_bytes = 0
    with tarfile.open(archive, "r:gz") as tf:
        for member in tf.getmembers():
            path = member.name.removeprefix("./").rstrip("/") or "."
            if member.isfile():
                kind = "regular"
                fp = tf.extractfile(member)
                first = classify(member, fp)
                fp = tf.extractfile(member)
                digest = sha256_stream(fp)
                total_regular_bytes += member.size
            elif member.isdir():
                kind, first, digest = "directory", {"kind": "directory"}, None
            elif member.issym():
                kind, first, digest = "symlink", {"kind": "symlink", "target": member.linkname}, None
            elif member.ischr():
                kind, first, digest = "char-device", {"kind": "char-device"}, None
            elif member.isblk():
                kind, first, digest = "block-device", {"kind": "block-device"}, None
            elif member.isfifo():
                kind, first, digest = "fifo", {"kind": "fifo"}, None
            else:
                kind, first, digest = "other", {"kind": "other"}, None
            counts[kind] = counts.get(kind, 0) + 1
            entries[path] = {
                "type": kind, "size": member.size, "mode_octal": f"{member.mode:04o}",
                "uid": member.uid, "gid": member.gid, "mtime": int(member.mtime),
                "sha256": digest, **first,
            }
    return {
        "archive": archive.name,
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "members": len(entries), "counts": counts,
        "regular_file_bytes": total_regular_bytes, "entries": entries,
    }


def main() -> None:
    reports = {name: inventory(name) for name in ARCHIVES}
    left, right = reports["U7"]["entries"], reports["U9"]["entries"]
    paths = sorted(set(left) | set(right))
    comparison = {"identical": [], "changed": [], "U7_only": [], "U9_only": []}
    for path in paths:
        a, b = left.get(path), right.get(path)
        if a is None:
            comparison["U9_only"].append(path)
        elif b is None:
            comparison["U7_only"].append(path)
        elif a["type"] == b["type"] and a["sha256"] == b["sha256"] and a["mode_octal"] == b["mode_octal"] and a.get("target") == b.get("target"):
            comparison["identical"].append(path)
        else:
            comparison["changed"].append({"path": path, "U7": a, "U9": b})
    output = {
        "scope": "read-only inventory of the complete tar archives; no firmware execution",
        "U7": reports["U7"], "U9": reports["U9"],
        "comparison": comparison,
    }
    out = ROOT / "analysis" / "rootfs-inventory.json"
    out.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {out.relative_to(ROOT)}")
    for name, report in reports.items():
        elf = [e for e in report["entries"].values() if e.get("kind") == "ELF"]
        print(name, "members", report["members"], "regular bytes", report["regular_file_bytes"],
              "ELF", len(elf), "ELF architectures", sorted({e["machine"] for e in elf}))
    print("comparison", {key: len(value) for key, value in comparison.items()})


if __name__ == "__main__":
    main()
