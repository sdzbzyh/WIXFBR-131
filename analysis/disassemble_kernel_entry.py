#!/usr/bin/env python3
"""Disassemble only the MIPS kernel entry/stub bytes; never execute firmware."""
from __future__ import annotations

import json
from pathlib import Path

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "analysis" / "extracted" / "manifest.json"
OUTPUT = ROOT / "analysis" / "kernel-entry-disassembly.txt"

# The entry stub's own direct call goes to load_address + 0x259c. This is
# read from the disassembly and is intentionally printed as an address offset,
# not treated as a proven function name or hardware register map.
ENTRY_BYTES = 0x80
STUB_OFFSET = 0x259C
STUB_BYTES = 0x40


def decode(data: bytes, address: int) -> list[str]:
    decoder = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    return [f"{ins.address:08x}: {ins.mnemonic:<8} {ins.op_str}" for ins in decoder.disasm(data, address)]


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    lines = [
        "WIXFBR-131 U-Boot kernel entry disassembly",
        "Static bytes only: no kernel, firmware, or extracted binary was executed.",
        "Decoder: Capstone MIPS32, big-endian; addresses use the U-Boot uImage load address.",
        "The raw kernels are not ELF files. Entry/stub offsets are derived from the committed uImage manifest.",
        "",
    ]
    signatures = {}
    for image in manifest["images"]:
        role = "NP" if "NP" in image["logical_path_from_boot_log"] else "WP"
        load = int(image["header"]["load_address"], 16)
        entry = int(image["header"]["entry_point"], 16)
        entry_offset = entry - load
        raw_path = ROOT / "analysis" / "extracted" / image["kernel_file"]
        raw = raw_path.read_bytes()
        entry_code = raw[entry_offset : entry_offset + ENTRY_BYTES]
        stub_code = raw[STUB_OFFSET : STUB_OFFSET + STUB_BYTES]
        key = f"{role}_entry_stub"
        signatures.setdefault(key, []).append((image["source"], entry_code, stub_code))
        lines += [
            f"## {image['source']} /boot/uImage{role}",
            f"load_address=0x{load:08x} entry=0x{entry:08x} entry_offset=0x{entry_offset:x}",
            "Entry (first 0x80 bytes):",
            *decode(entry_code, entry),
            f"Entry stub at image offset 0x{STUB_OFFSET:x} (no symbol name assigned):",
            *decode(stub_code, load + STUB_OFFSET),
            "",
        ]
    lines.append("## Cross-release byte checks")
    for key, records in signatures.items():
        u7 = next((record for record in records if record[0] == "U7.bin"), None)
        u9 = next((record for record in records if record[0] == "U9.bin"), None)
        if u7 and u9:
            lines.append(
                f"{key}: U7/U9 entry bytes identical={u7[1] == u9[1]}; "
                f"stub bytes identical={u7[2] == u9[2]}"
            )
    lines += [
        "",
        "Interpretation limit: code reads a word at KSEG1-style address 0xbfc024fc, compares it with 0x1d1ec0de, "
        "and if equal loads a target from 0xbfc024f8 and jumps to it. Otherwise it returns to the regular startup path. "
        "This is an observed handoff check; its producer, exact hardware mapping, and purpose are not established here.",
        "",
    ]
    OUTPUT.write_text("\n".join(lines))
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print("\n".join(line for line in lines if line.startswith("NP_entry") or line.startswith("WP_entry")))


if __name__ == "__main__":
    main()
