#!/usr/bin/env python3
"""Carve and validate embedded legacy U-Boot kernel images from U7/U9.

Only writes an image when both the U-Boot header CRC and payload CRC pass.
Gzip payloads are decompressed to raw kernel binaries; they are never executed.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "extracted"
MAGIC = b"\x27\x05\x19\x56"
# U-Boot legacy image header: seven big-endian u32 values, four byte fields,
# and a 32-byte name field.
HEADER = struct.Struct(">7I4B32s")
EXPECTED = {
    0x9E700000: "uImageWP",
    0x9EB00000: "uImageNP",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def all_magic_offsets(data: bytes):
    pos = 0
    while True:
        pos = data.find(MAGIC, pos)
        if pos < 0:
            return
        yield pos
        pos += 1


def kernel_version(raw: bytes) -> str | None:
    match = re.search(rb"Linux version [^\x00\r\n]{1,200}", raw)
    return match.group().decode("ascii", "replace") if match else None


def decompress_payload(payload: bytes) -> bytes | None:
    """Return decompressed kernel bytes, rejecting CRC-valid but malformed gzip streams."""
    try:
        return gzip.decompress(payload)
    except (OSError, EOFError, zlib.error):
        return None


def parse_candidate(image: bytes, offset: int) -> dict | None:
    """Return a header/payload record only when legacy header and payload CRCs pass."""
    if offset < 0 or offset + HEADER.size > len(image):
        return None
    values = HEADER.unpack_from(image, offset)
    magic, header_crc, timestamp, data_size, load, entry, data_crc, os_id, arch, typ, comp, raw_name = values
    if magic != 0x27051956 or data_size > len(image) - offset - HEADER.size:
        return None
    header = bytearray(image[offset : offset + HEADER.size])
    header[4:8] = b"\0\0\0\0"
    if zlib.crc32(header) & 0xFFFFFFFF != header_crc:
        return None
    payload = image[offset + HEADER.size : offset + HEADER.size + data_size]
    if zlib.crc32(payload) & 0xFFFFFFFF != data_crc:
        return None
    if arch != 5 or typ != 2 or comp != 1:
        return None
    return {
        "header_crc": header_crc,
        "timestamp": timestamp,
        "data_size": data_size,
        "load": load,
        "entry": entry,
        "data_crc": data_crc,
        "os_id": os_id,
        "arch": arch,
        "type": typ,
        "compression": comp,
        "name": raw_name,
        "payload": payload,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    for input_name in ("U7.bin", "U9.bin"):
        image = (ROOT / input_name).read_bytes()
        found = set()
        for offset in all_magic_offsets(image):
            if offset + HEADER.size > len(image):
                continue
            candidate = parse_candidate(image, offset)
            if candidate is None:
                continue
            logical_name = EXPECTED.get(candidate["load"])
            if logical_name is None or logical_name in found:
                continue
            header_crc = candidate["header_crc"]
            timestamp = candidate["timestamp"]
            data_size = candidate["data_size"]
            load = candidate["load"]
            entry = candidate["entry"]
            data_crc = candidate["data_crc"]
            os_id = candidate["os_id"]
            arch = candidate["arch"]
            typ = candidate["type"]
            comp = candidate["compression"]
            raw_name = candidate["name"]
            payload = candidate["payload"]
            kernel = decompress_payload(payload)
            if kernel is None:
                continue
            uimage_bytes = image[offset : offset + HEADER.size + data_size]
            stem = f"{input_name.removesuffix('.bin')}_{logical_name}"
            uimage_path = OUT / f"{stem}.uImage"
            kernel_path = OUT / f"{stem}.kernel.bin"
            uimage_path.write_bytes(uimage_bytes)
            kernel_path.write_bytes(kernel)
            found.add(logical_name)
            records.append({
                "source": input_name,
                "source_sha256": sha256(image),
                "offset": offset,
                "logical_path_from_boot_log": f"/boot/{logical_name}",
                "uimage_file": uimage_path.name,
                "uimage_size": len(uimage_bytes),
                "uimage_sha256": sha256(uimage_bytes),
                "payload_size_gzip": len(payload),
                "payload_sha256": sha256(payload),
                "kernel_file": kernel_path.name,
                "kernel_size_decompressed": len(kernel),
                "kernel_sha256": sha256(kernel),
                "kernel_version_string": kernel_version(kernel),
                "header": {
                    "header_crc32": f"{header_crc:08x}",
                    "header_crc32_verified": True,
                    "payload_crc32": f"{data_crc:08x}",
                    "payload_crc32_verified": True,
                    "timestamp_unix": timestamp,
                    "data_size": data_size,
                    "load_address": f"0x{load:08x}",
                    "entry_point": f"0x{entry:08x}",
                    "os_id": os_id,
                    "architecture_id": arch,
                    "image_type_id": typ,
                    "compression_id": comp,
                    "name": raw_name.split(b"\0", 1)[0].decode("ascii", "replace"),
                },
            })
        missing = set(EXPECTED.values()) - found
        if missing:
            raise SystemExit(f"{input_name}: validated legacy image(s) not found: {sorted(missing)}")

    records.sort(key=lambda r: (r["source"], r["logical_path_from_boot_log"]))
    manifest = {
        "scope": "CRC-validated U-Boot legacy kernel-image carving; no execution",
        "count": len(records),
        "images": records,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for r in records:
        print(f"{r['source']} + 0x{r['offset']:x}: {r['logical_path_from_boot_log']} "
              f"{r['uimage_size']} bytes; kernel {r['kernel_size_decompressed']} bytes; "
              f"{r['kernel_version_string']}")


if __name__ == "__main__":
    main()
