#!/usr/bin/env python3
"""Static function-level comparison of Beceem drxvi314 NP/WP modules."""
from __future__ import annotations

from io import BytesIO
import hashlib
from pathlib import Path
import tarfile

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ("U7", "U9")
ROLES = ("np", "wp")
MODULE = "drxvi314"
FUNCTIONS = (
    "InitCardAndDownloadFirmware", "open_firmware_file", "BcmFileDownload",
    "bcm_ioctl_cfg_download", "BcmInitNVM", "BcmGetNvmType",
    "ReadDSDHeader", "ReadDSDSignature", "BcmGetActiveDSD",
    "ValidateDSDParamsChecksum", "doPowerAutoCorrection",
    "BcmGetFlashCSInfo", "BcmFlash2xBulkWrite", "FlashSectorErase",
    "GdmaInterfaceInit", "ShmInterfaceInit", "register_control_device_interface",
)
OUTPUT = ROOT / "analysis/beceem-wimax-disassembly.txt"
RELOC_NAMES = {2: "R_MIPS_32", 3: "R_MIPS_REL32", 4: "R_MIPS_26", 5: "R_MIPS_HI16", 6: "R_MIPS_LO16", 7: "R_MIPS_GPREL16", 10: "R_MIPS_PC16", 11: "R_MIPS_GPREL32", 12: "R_MIPS_GOT16"}


def get_module(release: str, role: str) -> bytes:
    archive_path = ROOT / "analysis/rootfs" / f"{release}-rootfs.tar.gz"
    wanted = f"./root/{MODULE}_{role}.ko"
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name == wanted:
                fileobj = archive.extractfile(member)
                if fileobj:
                    return fileobj.read()
    raise FileNotFoundError(f"{wanted} missing from {archive_path}")


def readable_string(data: bytes, offset: int) -> str | None:
    if offset < 0 or offset >= len(data):
        return None
    end = data.find(b"\0", offset)
    raw = data[offset : end if end >= 0 else len(data)]
    if raw and all(byte == 9 or 0x20 <= byte < 0x7f for byte in raw):
        return raw.decode("ascii", "replace")
    return None


def load(data: bytes):
    elf = ELFFile(BytesIO(data))
    if elf.elfclass != 32 or elf.little_endian or elf.header.e_machine != "EM_MIPS" or elf.header.e_type != "ET_REL":
        raise SystemExit("Expected 32-bit big-endian MIPS ET_REL module")
    symbols = elf.get_section_by_name(".symtab")
    functions = {s.name: s for s in symbols.iter_symbols() if s.name and s["st_info"]["type"] == "STT_FUNC"}
    relocations = {int(s.header.sh_info): s for s in elf.iter_sections() if s.header.sh_type in ("SHT_REL", "SHT_RELA")}
    return elf, functions, relocations


def decode(elf, functions, relocations, name: str, md):
    symbol = functions[name]
    section_index = int(symbol.entry.st_shndx)
    section = elf.get_section(section_index)
    start, size = int(symbol.entry.st_value), int(symbol.entry.st_size)
    reloc_map, signature = {}, []
    relsec = relocations.get(section_index)
    if relsec:
        symtab = elf.get_section(int(relsec.header.sh_link))
        for rel in relsec.iter_relocations():
            target = symtab.get_symbol(int(rel.entry.r_info_sym))
            kind = int(rel.entry.r_info_type)
            target_section = str(target.entry.st_shndx)
            literal = None
            if isinstance(target.entry.st_shndx, int):
                target_sec = elf.get_section(int(target.entry.st_shndx))
                target_section = target_sec.name
                if target.name and target_sec.name.startswith(".rodata"):
                    offset = int(target.entry.st_value)
                    if rel.is_RELA():
                        offset += int(rel.entry.r_addend)
                    literal = readable_string(target_sec.data(), offset)
            label = f"{RELOC_NAMES.get(kind, f'R_MIPS_{kind}')} {target.name or '<section>'}"
            if literal:
                label += f" => {literal!r}"
            location = int(rel.entry.r_offset)
            reloc_map.setdefault(location, []).append(label)
            signature.append((location, kind, target.name, target_section, literal))
    body = section.data()[start : start + size]
    lines = []
    for insn in md.disasm(body, start):
        line = f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip()
        for annotation in reloc_map.get(insn.address, []):
            line += f"    # {annotation}"
        lines.append(line)
    meta = (section.name, size, hashlib.sha256(body).hexdigest(), tuple(sorted(signature)))
    return meta, lines


def main() -> None:
    modules = {}
    module_hashes = {}
    for release in RELEASES:
        for role in ROLES:
            data = get_module(release, role)
            module_hashes[(release, role)] = hashlib.sha256(data).hexdigest()
            modules[(release, role)] = load(data)
    for key, (_, functions, _) in modules.items():
        missing = [name for name in FUNCTIONS if name not in functions]
        if missing:
            raise SystemExit(f"{key} missing functions: {', '.join(missing)}")

    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    output = [
        "# Static MIPS32 big-endian ET_REL disassembly: Beceem drxvi314 NP/WP",
        "# The NP/WP modules were read from archived rootfs images; neither was loaded or executed.",
        "# Selected functions cover firmware acquisition, NVM/DSD, flash metadata, GDMA/SHM and control setup.",
    ]
    for (release, role), digest in module_hashes.items():
        output.append(f"# {release} {role.upper()} module SHA-256: {digest}")
    output.append("")

    code_diffs, reloc_diffs, literal_diffs = [], [], []
    for name in FUNCTIONS:
        decoded = {key: decode(elf, functions, relocs, name, md) for key, (elf, functions, relocs) in modules.items()}
        metas = {key: value[0] for key, value in decoded.items()}
        reference = metas[("U7", "np")]
        code_same = all(meta[:3] == reference[:3] for meta in metas.values())
        relocs_same = all(tuple(x[:4] for x in meta[3]) == tuple(x[:4] for x in reference[3]) for meta in metas.values())
        literals_same = all(tuple(x[4] for x in meta[3]) == tuple(x[4] for x in reference[3]) for meta in metas.values())
        if not code_same:
            code_diffs.append(name)
        if not relocs_same:
            reloc_diffs.append(name)
        if not literals_same:
            literal_diffs.append(name)
        if code_same and relocs_same and literals_same:
            section, size, digest, _ = reference
            output.append(f"## {name} — identical in U7/U9 NP/WP; {section}, {size} bytes, SHA-256 {digest}")
            output.extend(decoded[("U7", "np")][1])
        else:
            for release in RELEASES:
                for role in ROLES:
                    section, size, digest, _ = metas[(release, role)]
                    output.append(f"## {name} — {release} {role.upper()}; {section}, {size} bytes, SHA-256 {digest}")
                    output.extend(decoded[(release, role)][1])
        output.append("")

    output.append("## Cross-image comparison of selected functions")
    output.append(f"Instruction-code-identical functions: {len(FUNCTIONS) - len(code_diffs)}/{len(FUNCTIONS)}")
    output.append(f"Functions with changed relocation target signatures: {len(reloc_diffs)}")
    output.append(f"Functions with changed referenced string literals: {len(literal_diffs)}")
    output.append("Code differences: " + (", ".join(code_diffs) if code_diffs else "none"))
    output.append("Relocation differences: " + (", ".join(reloc_diffs) if reloc_diffs else "none"))
    output.append("Literal differences: " + (", ".join(literal_diffs) if literal_diffs else "none"))
    OUTPUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    for (release, role), digest in module_hashes.items():
        print(f"  {release} {role.upper()} SHA-256: {digest}")
    print(f"  selected function code identical: {len(FUNCTIONS) - len(code_diffs)}/{len(FUNCTIONS)}")
    print(f"  selected functions with changed literals: {len(literal_diffs)}")
    if code_diffs:
        print("  code differences:", ", ".join(code_diffs))


if __name__ == "__main__":
    main()
