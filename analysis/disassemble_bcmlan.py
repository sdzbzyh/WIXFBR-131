#!/usr/bin/env python3
"""Static disassembly of the proprietary BCS LAN/AR8236 platform module."""
from __future__ import annotations

from io import BytesIO
import hashlib
from pathlib import Path
import tarfile

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ("U7", "U9")
MODULE = "./root/bcmlan.ko"
OUTPUT = ROOT / "analysis/bcmlan-disassembly.txt"
RELOC_NAMES = {2: "R_MIPS_32", 3: "R_MIPS_REL32", 4: "R_MIPS_26", 5: "R_MIPS_HI16", 6: "R_MIPS_LO16", 7: "R_MIPS_GPREL16", 10: "R_MIPS_PC16", 11: "R_MIPS_GPREL32", 12: "R_MIPS_GOT16"}


def read_module(release: str) -> bytes:
    path = ROOT / "analysis/rootfs" / f"{release}-rootfs.tar.gz"
    with tarfile.open(path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name == MODULE:
                stream = archive.extractfile(member)
                if stream:
                    return stream.read()
    raise FileNotFoundError(f"{MODULE} missing from {path}")


def literal_at(data: bytes, offset: int) -> str | None:
    if not 0 <= offset < len(data):
        return None
    end = data.find(b"\0", offset)
    raw = data[offset : end if end >= 0 else len(data)]
    if raw and all(byte == 9 or 0x20 <= byte < 0x7f for byte in raw):
        return raw.decode("ascii", "replace")
    return None


def parse(data: bytes):
    elf = ELFFile(BytesIO(data))
    if elf.elfclass != 32 or elf.little_endian or elf.header.e_machine != "EM_MIPS" or elf.header.e_type != "ET_REL":
        raise SystemExit("Expected 32-bit big-endian MIPS ET_REL module")
    symbols = elf.get_section_by_name(".symtab")
    functions = [s for s in symbols.iter_symbols() if s.name and s["st_info"]["type"] == "STT_FUNC"]
    relocations = {int(s.header.sh_info): s for s in elf.iter_sections() if s.header.sh_type in ("SHT_REL", "SHT_RELA")}
    return elf, functions, relocations, symbols


def render_function(elf, symbol, relocations, md):
    index = int(symbol.entry.st_shndx)
    section = elf.get_section(index)
    start, size = int(symbol.entry.st_value), int(symbol.entry.st_size)
    data = section.data()
    body = data[start : start + size]
    relocation_map = {}
    signature = []
    relsec = relocations.get(index)
    if relsec:
        symtab = elf.get_section(int(relsec.header.sh_link))
        for rel in relsec.iter_relocations():
            target = symtab.get_symbol(int(rel.entry.r_info_sym))
            kind = int(rel.entry.r_info_type)
            target_section = str(target.entry.st_shndx)
            text = None
            if isinstance(target.entry.st_shndx, int):
                target_sec = elf.get_section(int(target.entry.st_shndx))
                target_section = target_sec.name
                if target.name and target_sec.name.startswith(".rodata"):
                    off = int(target.entry.st_value)
                    if rel.is_RELA():
                        off += int(rel.entry.r_addend)
                    text = literal_at(target_sec.data(), off)
            note = f"{RELOC_NAMES.get(kind, f'R_MIPS_{kind}')} {target.name or '<section>'}"
            if text:
                note += f" => {text!r}"
            place = int(rel.entry.r_offset)
            relocation_map.setdefault(place, []).append(note)
            signature.append((place, kind, target.name, target_section, text))
    lines = []
    for insn in md.disasm(body, start):
        line = f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip()
        for note in relocation_map.get(insn.address, []):
            line += f"    # {note}"
        lines.append(line)
    return (section.name, size, hashlib.sha256(body).hexdigest(), tuple(sorted(signature))), lines


def main() -> None:
    blobs = {release: read_module(release) for release in RELEASES}
    hashes = {release: hashlib.sha256(data).hexdigest() for release, data in blobs.items()}
    if blobs["U7"] != blobs["U9"]:
        raise SystemExit("U7/U9 bcmlan modules differ; do not compare only one without reviewing the delta")
    elf, functions, relocations, symtab = parse(blobs["U7"])
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    output = [
        "# Static MIPS32 big-endian ET_REL disassembly: bcmlan.ko",
        "# U7 and U9 module files are byte-identical; this is a static analysis, no module was loaded.",
        f"# SHA-256: {hashes['U7']}",
        "# Module metadata and imports are printed after selected function bodies.", "",
    ]
    names = ("init_module", "bcm_device_poll", "intr_handler", "bcm_tasklet_handler", "bcm_recieve_handler", "isPktAvailInDMA", "ar8236_phy_setup", "ar8236_phy_is_link_alive", "ar8236_mii_read", "ar8236_mii_write", "athrs26_mdio_read", "athrs26_mdio_write", "cleanup_module")
    by_name = {s.name: s for s in functions}
    for name in names:
        symbol = by_name.get(name)
        if symbol is None:
            raise SystemExit(f"Missing function {name}")
        meta, lines = render_function(elf, symbol, relocations, md)
        output.append(f"## {name} — {meta[0]}, {meta[1]} bytes, SHA-256 {meta[2]}")
        output.extend(lines)
        output.append("")

    output.append("## Module metadata and imports")
    modinfo = elf.get_section_by_name(".modinfo")
    info = modinfo.data().replace(b"\0", b" | ").decode("ascii", "replace").rstrip(" |") if modinfo else "none"
    output.append("modinfo: " + info)
    output.append("Undefined symbols: " + ", ".join(s.name for s in symtab.iter_symbols() if s.name and s.entry.st_shndx == "SHN_UNDEF"))
    output.append("")
    OUTPUT.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(f"  U7/U9 SHA-256: {hashes['U7']}")
    print(f"  selected functions: {len(names)}")


if __name__ == "__main__":
    main()
