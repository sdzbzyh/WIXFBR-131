#!/usr/bin/env python3
"""Disassemble selected RT3052 iNIC functions from U7/U9 without execution.

The ET_REL objects are inspected section-by-section. MIPS relocations are shown
beside instructions so kernel imports and local calls remain identifiable.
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
BINARY = "./lib/modules/2.6.29.4/kernel/drivers/wifi/rt3052_iNIC.ko"
OUTPUT = ROOT / "analysis/inic-driver-disassembly.txt"
FUNCTIONS = (
    "_upload_firmware", "_upload_profile", "ReadCrcHeader",
    "RaCfgUploadAction", "RaCfgInitCfgAction", "RaCfgOpenAction",
    "RaCfgTaskThread", "rlk_inic_init", "mii_open", "mii_close",
    "mii_send_packet", "in_band_rcv", "my_br_handle_frame",
    "racfg_inband_hook_init", "racfg_frame_handle", "rlk_inic_mii_xmit",
    "rlk_inic_set_mac", "rlk_inic_check_mac",
)
RELOC_NAMES = {
    2: "R_MIPS_32", 3: "R_MIPS_REL32", 4: "R_MIPS_26",
    5: "R_MIPS_HI16", 6: "R_MIPS_LO16", 7: "R_MIPS_GPREL16",
    10: "R_MIPS_PC16", 11: "R_MIPS_GPREL32", 12: "R_MIPS_GOT16",
}


def get_binary(archive_path: Path) -> bytes:
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name in (BINARY, BINARY.removeprefix("./")):
                stream = archive.extractfile(member)
                if stream is not None:
                    return stream.read()
    raise FileNotFoundError(f"{BINARY} not found in {archive_path}")


def c_string(data: bytes, offset: int) -> str | None:
    if offset < 0 or offset >= len(data):
        return None
    end = data.find(b"\0", offset)
    if end < 0:
        end = len(data)
    value = data[offset:end]
    if not value or not all(byte == 9 or 0x20 <= byte < 0x7f for byte in value):
        return None
    return value.decode("ascii", "replace")


def index_elf(data: bytes):
    elf = ELFFile(BytesIO(data))
    if elf.elfclass != 32 or elf.little_endian or elf.header.e_machine != "EM_MIPS" or elf.header.e_type != "ET_REL":
        raise SystemExit("Expected a 32-bit big-endian MIPS relocatable module")
    symtab = elf.get_section_by_name(".symtab")
    if symtab is None:
        raise SystemExit("Module has no symbol table")
    symbols = {}
    for symbol in symtab.iter_symbols():
        if symbol.name and symbol["st_info"]["type"] == "STT_FUNC":
            symbols.setdefault(symbol.name, symbol)
    relocs_by_section = {}
    for section in elf.iter_sections():
        if section.header.sh_type in ("SHT_REL", "SHT_RELA"):
            relocs_by_section[int(section.header.sh_info)] = section
    return elf, symbols, relocs_by_section


def section_relocations(elf, relocs_by_section, section_index):
    relsec = relocs_by_section.get(section_index)
    if relsec is None:
        return {}, ()
    linked_symbols = elf.get_section(int(relsec.header.sh_link))
    by_offset = {}
    signature = []
    for rel in relsec.iter_relocations():
        sym = linked_symbols.get_symbol(int(rel.entry.r_info_sym))
        kind = int(rel.entry.r_info_type)
        label = f"{RELOC_NAMES.get(kind, f'R_MIPS_{kind}')} {sym.name or '<section>'}"
        target_sec_idx = sym.entry.st_shndx
        target_section_name = str(target_sec_idx)
        text = None
        if isinstance(target_sec_idx, int):
            target_sec = elf.get_section(target_sec_idx)
            target_section_name = target_sec.name
            if sym.name and target_sec.name.startswith(".rodata"):
                offset = int(sym.entry.st_value)
                if rel.is_RELA():
                    offset += int(rel.entry.r_addend)
                text = c_string(target_sec.data(), offset)
                if text:
                    label += f" => {text!r}"
        at = int(rel.entry.r_offset)
        by_offset.setdefault(at, []).append(label)
        signature.append((at, kind, sym.name, target_section_name, text))
    return by_offset, tuple(sorted(signature))


def render_function(release, elf, symbols, relocs_by_section, name, md):
    symbol = symbols[name]
    sec_idx = int(symbol.entry.st_shndx)
    sec = elf.get_section(sec_idx)
    data = sec.data()
    start = int(symbol.entry.st_value)
    size = int(symbol.entry.st_size)
    relocs, signature = section_relocations(elf, relocs_by_section, sec_idx)
    body = data[start : start + size]
    lines = []
    for insn in md.disasm(body, start):
        line = f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip()
        for relocation in relocs.get(insn.address, []):
            line += f"    # {relocation}"
        lines.append(line)
    digest = hashlib.sha256(body).hexdigest()
    metadata = (sec.name, size, digest, signature)
    return metadata, lines


def main() -> None:
    images = {name: get_binary(path) for name, path in ARCHIVES.items()}
    module_hashes = {name: hashlib.sha256(data).hexdigest() for name, data in images.items()}
    indexed = {name: index_elf(data) for name, data in images.items()}
    for release, (_, symbols, _) in indexed.items():
        missing = [name for name in FUNCTIONS if name not in symbols]
        if missing:
            raise SystemExit(f"{release} missing expected functions: {', '.join(missing)}")

    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    output = [
        "# Static MIPS32 big-endian ET_REL disassembly: RT3052 iNIC driver",
        "# U7/U9 full module binaries differ, so selected function bodies and relocations are compared individually.",
        "# Neither module was executed or loaded.",
        f"# U7 module SHA-256: {module_hashes['U7']}",
        f"# U9 module SHA-256: {module_hashes['U9']}",
        "# Relocation comments show unresolved external/local references; this is not decompiled source.",
        "",
    ]
    code_differences = []
    relocation_differences = []
    literal_differences = []
    for name in FUNCTIONS:
        rendered = {}
        for release, (elf, symbols, relocs_by_section) in indexed.items():
            rendered[release] = render_function(release, elf, symbols, relocs_by_section, name, md)
        meta7, meta9 = rendered["U7"][0], rendered["U9"][0]
        same_code = meta7[:3] == meta9[:3]
        same_reloc_targets = tuple(row[:4] for row in meta7[3]) == tuple(row[:4] for row in meta9[3])
        same_literals = tuple(row[4] for row in meta7[3]) == tuple(row[4] for row in meta9[3])
        if not same_code:
            code_differences.append(name)
        if not same_reloc_targets:
            relocation_differences.append(name)
        if not same_literals:
            literal_differences.append(name)

        if same_code and same_reloc_targets and same_literals:
            sec_name, size, digest, _ = meta7
            output.append(f"## {name} — U7/U9 identical; {sec_name}, {size} bytes, SHA-256 {digest}")
            output.extend(rendered["U7"][1])
        else:
            reason = []
            if same_code:
                reason.append("instruction bytes match")
            if not same_reloc_targets:
                reason.append("relocation targets differ")
            if not same_literals:
                reason.append("referenced literals differ")
            for release in ("U7", "U9"):
                sec_name, size, digest, _ = rendered[release][0]
                output.append(f"## {name} — {release}; {sec_name}, {size} bytes, SHA-256 {digest}; {'; '.join(reason)}")
                output.extend(rendered[release][1])
        output.append("")

    output.append("## Function-level comparison")
    output.append(f"Selected function instruction bytes identical: {len(FUNCTIONS) - len(code_differences)}/{len(FUNCTIONS)}")
    output.append(f"Functions with differing relocation target signatures: {len(relocation_differences)}")
    output.append(f"Functions referencing changed local literals: {len(literal_differences)}")
    output.append("Code differences: " + (", ".join(code_differences) if code_differences else "none"))
    output.append("Relocation target differences: " + (", ".join(relocation_differences) if relocation_differences else "none"))
    output.append("Literal-content differences: " + (", ".join(literal_differences) if literal_differences else "none"))
    OUTPUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(f"  U7 module SHA-256: {module_hashes['U7']}")
    print(f"  U9 module SHA-256: {module_hashes['U9']}")
    print(f"  selected function code bodies identical: {len(FUNCTIONS) - len(code_differences)}/{len(FUNCTIONS)}")
    print(f"  functions with changed literal references: {len(literal_differences)}")
    if code_differences:
        print("  code differences:", ", ".join(code_differences))


if __name__ == "__main__":
    main()
