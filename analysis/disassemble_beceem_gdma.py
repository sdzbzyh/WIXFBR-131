#!/usr/bin/env python3
"""Disassemble the proprietary BCS5350 GDMA module without loading/executing it."""
from __future__ import annotations

from io import BytesIO
import hashlib
from pathlib import Path
import tarfile

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = {name: ROOT / "analysis/rootfs" / f"{name}-rootfs.tar.gz" for name in ("U7", "U9")}
BINARY = "./root/bcm_gdma.ko"
OUTPUT = ROOT / "analysis/beceem-gdma-disassembly.txt"
FUNCTIONS = (
    "gdma_init", "gdma_exit", "bcm_irq_cnxt", "gdma_intr_handler",
    "gdma_desc_processor", "submit_to_gdma", "create_gdma_desc",
    "submit_to_dma_fifo", "bcm_memcpy_gdma", "get_gdma_desc",
    "is_space_avail_in_cmd_fifo", "free_space_avail_in_cmd_fifo",
    "get_shm_id", "init_shm_id", "incr_shm_id", "PowerSaveModeInitCallback",
    "PowerSaveModeDeInitCallback",
)
RELOC_NAMES = {2: "R_MIPS_32", 3: "R_MIPS_REL32", 4: "R_MIPS_26", 5: "R_MIPS_HI16", 6: "R_MIPS_LO16", 7: "R_MIPS_GPREL16", 10: "R_MIPS_PC16", 11: "R_MIPS_GPREL32", 12: "R_MIPS_GOT16"}


def extract(archive_path: Path) -> bytes:
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name in (BINARY, BINARY.removeprefix("./")):
                stream = archive.extractfile(member)
                if stream:
                    return stream.read()
    raise FileNotFoundError(f"{BINARY} not found in {archive_path}")


def string_at(data: bytes, offset: int) -> str | None:
    if not 0 <= offset < len(data):
        return None
    end = data.find(b"\0", offset)
    text = data[offset : end if end >= 0 else len(data)]
    if text and all(byte == 9 or 0x20 <= byte < 0x7f for byte in text):
        return text.decode("ascii", "replace")
    return None


def parse(data: bytes):
    elf = ELFFile(BytesIO(data))
    if elf.elfclass != 32 or elf.little_endian or elf.header.e_machine != "EM_MIPS" or elf.header.e_type != "ET_REL":
        raise SystemExit("Expected 32-bit big-endian MIPS ET_REL")
    symtab = elf.get_section_by_name(".symtab")
    funcs = {s.name: s for s in symtab.iter_symbols() if s.name and s["st_info"]["type"] == "STT_FUNC"}
    reloc_sections = {int(s.header.sh_info): s for s in elf.iter_sections() if s.header.sh_type in ("SHT_REL", "SHT_RELA")}
    return elf, funcs, reloc_sections


def decode(elf, funcs, reloc_sections, name, md):
    symbol = funcs[name]
    index = int(symbol.entry.st_shndx)
    section = elf.get_section(index)
    data = section.data()
    start, size = int(symbol.entry.st_value), int(symbol.entry.st_size)
    relocation_map, signature = {}, []
    relsec = reloc_sections.get(index)
    if relsec:
        symtab = elf.get_section(int(relsec.header.sh_link))
        for rel in relsec.iter_relocations():
            target = symtab.get_symbol(int(rel.entry.r_info_sym))
            kind = int(rel.entry.r_info_type)
            target_sec = str(target.entry.st_shndx)
            text = None
            if isinstance(target.entry.st_shndx, int):
                target_section = elf.get_section(int(target.entry.st_shndx))
                target_sec = target_section.name
                if target.name and target_section.name.startswith(".rodata"):
                    off = int(target.entry.st_value)
                    if rel.is_RELA():
                        off += int(rel.entry.r_addend)
                    text = string_at(target_section.data(), off)
            label = f"{RELOC_NAMES.get(kind, f'R_MIPS_{kind}')} {target.name or '<section>'}"
            if text:
                label += f" => {text!r}"
            offset = int(rel.entry.r_offset)
            relocation_map.setdefault(offset, []).append(label)
            signature.append((offset, kind, target.name, target_sec, text))
    body = data[start : start + size]
    lines = []
    for insn in md.disasm(body, start):
        line = f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip()
        for annotation in relocation_map.get(insn.address, []):
            line += f"    # {annotation}"
        lines.append(line)
    digest = hashlib.sha256(body).hexdigest()
    return (section.name, size, digest, tuple(sorted(signature))), lines


def main() -> None:
    images = {name: extract(path) for name, path in ARCHIVES.items()}
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in images.items()}
    indexed = {name: parse(data) for name, data in images.items()}
    for release, (_, funcs, _) in indexed.items():
        missing = [name for name in FUNCTIONS if name not in funcs]
        if missing:
            raise SystemExit(f"{release} missing symbols: {', '.join(missing)}")

    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    output = [
        "# Static MIPS32 big-endian ET_REL disassembly: bcm_gdma.ko",
        "# U7/U9 binaries differ; selected functions are compared individually. Neither module was loaded or executed.",
        f"# U7 SHA-256: {hashes['U7']}", f"# U9 SHA-256: {hashes['U9']}",
        "# Relocation annotations identify unresolved kernel/Beceem APIs and local data references.", "",
    ]
    code_differences, relocation_differences, literal_differences = [], [], []
    for name in FUNCTIONS:
        pairs = {release: decode(elf, funcs, relocs, name, md) for release, (elf, funcs, relocs) in indexed.items()}
        meta7, meta9 = pairs["U7"][0], pairs["U9"][0]
        same_code = meta7[:3] == meta9[:3]
        same_targets = tuple(row[:4] for row in meta7[3]) == tuple(row[:4] for row in meta9[3])
        same_literals = tuple(row[4] for row in meta7[3]) == tuple(row[4] for row in meta9[3])
        if not same_code:
            code_differences.append(name)
        if not same_targets:
            relocation_differences.append(name)
        if not same_literals:
            literal_differences.append(name)
        if same_code and same_targets and same_literals:
            section, size, digest, _ = meta7
            output.append(f"## {name} — U7/U9 identical; {section}, {size} bytes, SHA-256 {digest}")
            output.extend(pairs["U7"][1])
        else:
            reason = []
            if same_code:
                reason.append("instruction bytes match")
            if not same_targets:
                reason.append("relocation targets differ")
            if not same_literals:
                reason.append("referenced literals differ")
            for release in ("U7", "U9"):
                section, size, digest, _ = pairs[release][0]
                output.append(f"## {name} — {release}; {section}, {size} bytes, SHA-256 {digest}; {'; '.join(reason)}")
                output.extend(pairs[release][1])
        output.append("")
    output.append("## Selected function comparison")
    output.append(f"Identical selected instruction bytes: {len(FUNCTIONS) - len(code_differences)}/{len(FUNCTIONS)}")
    output.append(f"Functions with changed relocation target signatures: {len(relocation_differences)}")
    output.append(f"Functions referencing changed literals: {len(literal_differences)}")
    output.append("Code differences: " + (", ".join(code_differences) if code_differences else "none"))
    output.append("Literal differences: " + (", ".join(literal_differences) if literal_differences else "none"))
    OUTPUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(f"  U7 SHA-256: {hashes['U7']}")
    print(f"  U9 SHA-256: {hashes['U9']}")
    print(f"  selected function code bodies identical: {len(FUNCTIONS) - len(code_differences)}/{len(FUNCTIONS)}")
    print(f"  functions with changed literal references: {len(literal_differences)}")
    if code_differences:
        print("  code differences:", ", ".join(code_differences))


if __name__ == "__main__":
    main()
