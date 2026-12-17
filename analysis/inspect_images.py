#!/usr/bin/env python3
"""Read-only triage of the two firmware-like blobs in the repository.

This intentionally does not execute or extract files from either input. It
uses only Python's standard library and reports container-looking fields,
hashes, entropy, printable runs, and byte-for-byte shared spans.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ("U7.bin", "U9.bin")
SQUASHFS_MAGIC = b"hsqs"


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = collections.Counter(data)
    size = len(data)
    return -sum((n / size) * math.log2(n / size) for n in counts.values())


def occurrences(data: bytes, needle: bytes, limit: int = 1000) -> list[int]:
    found: list[int] = []
    offset = 0
    while len(found) < limit:
        pos = data.find(needle, offset)
        if pos < 0:
            break
        found.append(pos)
        offset = pos + 1
    return found


def squashfs_fields(data: bytes) -> dict:
    # SquashFS v4 superblock fields are little-endian. Values below are
    # reported literally; in particular, a plausible magic is NOT proof that
    # the image is a valid or mountable SquashFS filesystem.
    if len(data) < 96 or data[:4] != SQUASHFS_MAGIC:
        return {"magic_matches_squashfs_le": data[:4] == SQUASHFS_MAGIC}
    u16 = lambda p: int.from_bytes(data[p : p + 2], "little")
    u32 = lambda p: int.from_bytes(data[p : p + 4], "little")
    u64 = lambda p: int.from_bytes(data[p : p + 8], "little")
    epoch = u32(8)
    try:
        timestamp = dt.datetime.fromtimestamp(epoch, tz=dt.timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        timestamp = None
    root_ref = u64(32)
    # SquashFS inode references are packed: high bits are the metadata block
    # offset and low 16 bits are the offset inside that uncompressed block.
    root_block = root_ref >> 16
    root_metadata_offset = root_ref & 0xFFFF
    bytes_used = u64(40)
    compression_id = u16(20)
    compression_names = {1: "gzip", 2: "lzma", 3: "lzo", 4: "xz", 5: "lz4", 6: "zstd"}
    return {
        "magic": data[:4].decode("ascii"),
        "inodes_field": u32(4),
        "timestamp_field_unix": epoch,
        "timestamp_utc_if_unix": timestamp,
        "block_size": u32(12),
        "fragment_count": u32(16),
        "compression_id": compression_id,
        "compression_name": compression_names.get(compression_id, "unknown"),
        "block_log": u16(22),
        "flags": u16(24),
        "uid_gid_count": u16(26),
        "major": u16(28),
        "minor": u16(30),
        "root_inode_reference_packed": root_ref,
        "root_inode_metadata_block_offset": root_block,
        "root_inode_offset_within_metadata_block": root_metadata_offset,
        "root_inode_block_exceeds_bytes_used": root_block >= bytes_used,
        "bytes_used": bytes_used,
        "superblock_claimed_data_fits_file": bytes_used <= len(data),
    }


def printable_run_count(data: bytes, minimum: int = 6) -> int:
    return sum(1 for run in re.findall(rb"[\x20-\x7e]+", data) if len(run) >= minimum)


def file_report(path: Path) -> dict:
    data = path.read_bytes()
    # Fixed offsets are used only for comparable, reproducible measurements.
    windows = [(0, min(0x70, len(data))), (0x70, min(0x617D4, len(data))),
               (0x617D4, min(0x853000, len(data))),
               (0x853000, min(0xC00000, len(data))),
               (0xC00000, min(0xF20000, len(data))),
               (0xF80000, len(data))]
    regions = []
    for start, end in windows:
        if end <= start:
            continue
        segment = data[start:end]
        regions.append({"start": start, "end_exclusive": end,
                        "length": end - start, "entropy_bits_per_byte": round(entropy(segment), 6),
                        "most_common_bytes": collections.Counter(segment).most_common(4)})
    last_non_ff = max((i for i, b in enumerate(data) if b != 0xFF), default=-1)
    return {
        "name": path.name,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "first_16_bytes_hex": data[:16].hex(" "),
        "squashfs_v4_interpretation": squashfs_fields(data),
        "last_non_ff_offset": last_non_ff,
        "raw_signature_offsets": {
            "gzip_header_1f8b": occurrences(data, b"\x1f\x8b"),
            "elf_magic": occurrences(data, b"\x7fELF"),
            "little_endian_squashfs_hsqs": occurrences(data, b"hsqs"),
        },
        "printable_ascii_runs_min_6_chars": printable_run_count(data),
        "regions": regions,
    }


def common_spans(a: bytes, b: bytes, minimum: int = 4096) -> list[dict]:
    spans = []
    start = None
    for pos, (x, y) in enumerate(zip(a, b)):
        if x == y and start is None:
            start = pos
        elif x != y and start is not None:
            if pos - start >= minimum:
                spans.append({"start": start, "end_exclusive": pos, "length": pos - start})
            start = None
    common_length = min(len(a), len(b))
    if start is not None and common_length - start >= minimum:
        spans.append({"start": start, "end_exclusive": common_length,
                      "length": common_length - start})
    return spans


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args()
    reports = [file_report(ROOT / name) for name in FILES]
    a = (ROOT / FILES[0]).read_bytes()
    b = (ROOT / FILES[1]).read_bytes()
    result = {
        "scope": "read-only static triage; no extraction, decryption, emulation, or execution",
        "files": reports,
        "comparison": {
            "same_size": len(a) == len(b),
            "equal_byte_count_at_same_offsets": sum(x == y for x, y in zip(a, b)),
            "shared_spans_at_least_4096_bytes": common_spans(a, b),
        },
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for item in reports:
            print(f"{item['name']}: {item['size_bytes']} bytes SHA256={item['sha256']}")
            print("  SquashFS fields:", json.dumps(item["squashfs_v4_interpretation"], sort_keys=True))
            print(f"  Printable runs (>=6 chars): {item['printable_ascii_runs_min_6_chars']}")
        print("Comparison:", json.dumps(result["comparison"], sort_keys=True))


if __name__ == "__main__":
    main()
