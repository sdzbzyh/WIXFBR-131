#!/usr/bin/env python3
"""Statically disassemble adjust_power's main routine and strings from U7/U9."""
from __future__ import annotations

from io import BytesIO
import hashlib
from pathlib import Path
import tarfile

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ("U7", "U9")
BINARY = "./bin/adjust_power"
OUTPUT = ROOT / "analysis/adjust-power-disassembly.txt"


def read_binary(release: str) -> bytes:
    archive_path = ROOT / "analysis/rootfs" / f"{release}-rootfs.tar.gz"
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name == BINARY:
                stream = archive.extractfile(member)
                if stream is not None:
                    return stream.read()
    raise FileNotFoundError(f"{BINARY} missing from {archive_path}")


def main() -> None:
    binaries = {release: read_binary(release) for release in RELEASES}
    hashes = {release: hashlib.sha256(blob).hexdigest() for release, blob in binaries.items()}
    if binaries["U7"] != binaries["U9"]:
        raise SystemExit(f"U7/U9 {BINARY} differs; review both versions separately")

    elf = ELFFile(BytesIO(binaries["U7"]))
    if elf.elfclass != 32 or elf.little_endian or elf.header.e_machine != "EM_MIPS" or elf.header.e_type != "ET_EXEC":
        raise SystemExit("Expected a 32-bit big-endian MIPS ET_EXEC binary")
    text = elf.get_section_by_name(".text")
    rodata = elf.get_section_by_name(".rodata")
    dynsym = elf.get_section_by_name(".dynsym")
    if not text or not rodata or not dynsym:
        raise SystemExit("Required ELF sections are missing")
    main_symbol = next((s for s in dynsym.iter_symbols() if s.name == "main"), None)
    if main_symbol is None:
        raise SystemExit("main symbol is missing from .dynsym")

    address = int(main_symbol.entry.st_value)
    size = int(main_symbol.entry.st_size)
    base = int(text.header.sh_addr)
    if address < base or address + size > base + len(text.data()):
        raise SystemExit("main symbol is outside .text")
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    instructions = list(md.disasm(text.data()[address - base : address - base + size], address))

    output = [
        "# Static MIPS32 big-endian disassembly: /bin/adjust_power main",
        "# U7 and U9 binaries are byte-identical; this file is static analysis only.",
        f"# SHA-256 (U7/U9): {hashes['U7']}",
        f"# main @ 0x{address:08x}, {size} bytes",
        "",
        "## main",
    ]
    output.extend(f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip() for insn in instructions)
    output.extend(("", "## printable .rodata strings"))
    raw = rodata.data()
    robase = int(rodata.header.sh_addr)
    pos = 0
    while pos < len(raw):
        end = raw.find(b"\0", pos)
        if end < 0:
            end = len(raw)
        value = raw[pos:end]
        if len(value) >= 3 and all(0x20 <= byte < 0x7F for byte in value):
            output.append(f"0x{robase + pos:08x}: {value.decode('ascii')}")
        pos = end + 1

    OUTPUT.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(f"  U7/U9 SHA-256: {hashes['U7']}")
    print(f"  main: 0x{address:08x}, {size} bytes, {len(instructions)} instructions")


if __name__ == "__main__":
    main()
