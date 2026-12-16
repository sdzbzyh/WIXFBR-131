#!/usr/bin/env python3
"""Statically disassemble selected MIPS firmware flash updater functions.

The input is the committed U7 rootfs archive. This script only parses ELF bytes;
it does not execute the target binary or invoke any updater/flash command.
"""
from __future__ import annotations

from io import BytesIO
import hashlib
from pathlib import Path
import tarfile

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = {name: ROOT / "analysis/rootfs" / f"{name}-rootfs.tar.gz" for name in ("U7", "U9")}
BINARY = "./bin/fwupgrade"
OUTPUT = ROOT / "analysis/flash-tool-disassembly.txt"


def get_binary(archive_path: Path) -> bytes:
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name in (BINARY, BINARY.removeprefix("./")):
                stream = archive.extractfile(member)
                if stream is None:
                    break
                return stream.read()
    raise FileNotFoundError(f"{BINARY} not found in {archive_path}")


def main() -> None:
    images = {name: get_binary(path) for name, path in ARCHIVES.items()}
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in images.items()}
    if len(set(hashes.values())) != 1:
        raise SystemExit(f"U7/U9 {BINARY} differ; analyze versions separately: {hashes}")

    elf = ELFFile(BytesIO(images["U7"]))
    if elf.elfclass != 32 or elf.little_endian or elf.header.e_machine != "EM_MIPS":
        raise SystemExit("Expected a 32-bit big-endian MIPS ELF")

    text = elf.get_section_by_name(".text")
    rodata = elf.get_section_by_name(".rodata")
    dynsym = elf.get_section_by_name(".dynsym")
    if not text or not rodata or not dynsym:
        raise SystemExit("Required ELF sections are missing")

    functions = {
        symbol.name: (int(symbol.entry.st_value), int(symbol.entry.st_size))
        for symbol in dynsym.iter_symbols()
        if symbol.name in {"main", "mtd_erase", "mtd_write"}
    }
    if set(functions) != {"main", "mtd_erase", "mtd_write"}:
        raise SystemExit(f"Expected updater function symbols, got: {sorted(functions)}")

    code = text.data()
    text_base = int(text.header.sh_addr)
    text_end = text_base + len(code)
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    instructions = {}
    for name, (address, size) in functions.items():
        start = address - text_base
        instructions[name] = list(md.disasm(code[start : start + size], address))

    # Retain directly-called local helpers which have no symbol-table name.
    symbol_ranges = [(address, address + size) for address, size in functions.values()]
    local_targets = set()
    for decoded in instructions.values():
        for insn in decoded:
            if insn.mnemonic == "jal":
                target_text = insn.op_str.split(",", 1)[0].strip()
                try:
                    target = int(target_text, 16)
                except ValueError:
                    continue
                covered = any(start <= target < end for start, end in symbol_ranges)
                if text_base <= target < text_end and not covered:
                    local_targets.add(target)

    output = [
        "# Static MIPS32 big-endian disassembly: U7 /bin/fwupgrade",
        "# Source: U7 and U9 rootfs archives; byte-identical updater binaries; neither was executed.",
        f"# SHA-256 (U7/U9): {hashes['U7']}",
        "# Symbol ranges come from the ELF dynamic symbol table. Local helper ranges",
        "# are bounded by the next known function symbol in .text.",
        "",
    ]
    for name in ("main", "mtd_erase", "mtd_write"):
        address, size = functions[name]
        output.append(f"## {name} @ 0x{address:08x}, {size} bytes")
        for insn in instructions[name]:
            output.append(f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip())
        output.append("")

    for target in sorted(local_targets):
        next_symbols = [address for address, _ in functions.values() if address > target]
        end = min(next_symbols) if next_symbols else text_end
        output.append(f"## local helper @ 0x{target:08x}, through 0x{end:08x} (inferred range)")
        start_offset = target - text_base
        helper = list(md.disasm(code[start_offset : end - text_base], target))
        for insn in helper:
            output.append(f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip())
        output.append("")

    output.append("## printable .rodata strings")
    raw = rodata.data()
    base = int(rodata.header.sh_addr)
    pos = 0
    while pos < len(raw):
        end = raw.find(b"\0", pos)
        if end < 0:
            end = len(raw)
        value = raw[pos:end]
        if len(value) >= 3 and all(0x20 <= byte < 0x7f for byte in value):
            output.append(f"0x{base + pos:08x}: {value.decode('ascii')}")
        pos = end + 1

    OUTPUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(f"  U7/U9 SHA-256: {hashes['U7']}")
    for name in ("main", "mtd_erase", "mtd_write"):
        address, size = functions[name]
        print(f"  {name}: 0x{address:08x}, {size} bytes")
    print(f"  local helper entries: {', '.join(f'0x{x:08x}' for x in sorted(local_targets)) or 'none'}")


if __name__ == "__main__":
    main()
