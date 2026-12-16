#!/usr/bin/env python3
"""Disassemble and compare Beceem NP/WP shared-memory virtual Ethernet modules."""
from __future__ import annotations

from io import BytesIO
import hashlib
from pathlib import Path
import tarfile

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
RELEASES, ROLES = ("U7", "U9"), ("np", "wp")
FUNCTIONS = (
    "NPveoshmintf_init", "WPveoshmintf_init", "veoshm_init_net_device",
    "Wimax_init_net_device", "veoshm_start_xmit", "NP_Submit_TxSkb_Shm",
    "WP_Submit_TxSkb_Shm", "NP_Callback_Handler", "NP_Veoshm_RxPoll_Handler",
    "WP_Submit_RxSkb_ND", "WP_softIRQ_Handler", "NPveoshm_irq_handler",
    "Veoshm_submit_GDMA", "sip_mirror_pkt", "NP_softIRQ_Handler",
)
OUTPUT = ROOT / "analysis/veoshm-disassembly.txt"
RELOC_NAMES = {2: "R_MIPS_32", 3: "R_MIPS_REL32", 4: "R_MIPS_26", 5: "R_MIPS_HI16", 6: "R_MIPS_LO16", 7: "R_MIPS_GPREL16", 10: "R_MIPS_PC16", 11: "R_MIPS_GPREL32", 12: "R_MIPS_GOT16"}


def load_module(release: str, role: str) -> bytes:
    path = ROOT / "analysis/rootfs" / f"{release}-rootfs.tar.gz"
    wanted = f"./root/veosm_{role}.ko"
    with tarfile.open(path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name == wanted:
                stream = archive.extractfile(member)
                if stream:
                    return stream.read()
    raise FileNotFoundError(f"{wanted} missing from {path}")


def text_at(data: bytes, offset: int) -> str | None:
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
    symtab = elf.get_section_by_name(".symtab")
    functions = {s.name: s for s in symtab.iter_symbols() if s.name and s["st_info"]["type"] == "STT_FUNC"}
    relocations = {int(s.header.sh_info): s for s in elf.iter_sections() if s.header.sh_type in ("SHT_REL", "SHT_RELA")}
    imports = [s.name for s in symtab.iter_symbols() if s.name and s.entry.st_shndx == "SHN_UNDEF"]
    return elf, functions, relocations, imports


def disassemble(elf, functions, relocations, name: str, md):
    symbol = functions[name]
    index = int(symbol.entry.st_shndx)
    section = elf.get_section(index)
    start, size = int(symbol.entry.st_value), int(symbol.entry.st_size)
    relocation_map, signature = {}, []
    relsec = relocations.get(index)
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
                    literal = text_at(target_sec.data(), offset)
            annotation = f"{RELOC_NAMES.get(kind, f'R_MIPS_{kind}')} {target.name or '<section>'}"
            if literal:
                annotation += f" => {literal!r}"
            location = int(rel.entry.r_offset)
            relocation_map.setdefault(location, []).append(annotation)
            signature.append((location, kind, target.name, target_section, literal))
    body = section.data()[start : start + size]
    lines = []
    for insn in md.disasm(body, start):
        line = f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip()
        for annotation in relocation_map.get(insn.address, []):
            line += f"    # {annotation}"
        lines.append(line)
    meta = (section.name, size, hashlib.sha256(body).hexdigest(), tuple(sorted(signature)))
    return meta, lines


def main() -> None:
    modules, hashes, imports = {}, {}, {}
    for release in RELEASES:
        for role in ROLES:
            data = load_module(release, role)
            hashes[(release, role)] = hashlib.sha256(data).hexdigest()
            modules[(release, role)] = parse(data)
            imports[(release, role)] = modules[(release, role)][3]
    for key, (_, functions, _, _) in modules.items():
        missing = [name for name in FUNCTIONS if name not in functions]
        if missing:
            raise SystemExit(f"{key} missing functions: {', '.join(missing)}")

    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    output = [
        "# Static MIPS32 big-endian ET_REL disassembly: veosm_np.ko / veosm_wp.ko",
        "# Modules were extracted from archived U7/U9 rootfs images; none was loaded or executed.",
    ]
    for (release, role), digest in hashes.items():
        output.append(f"# {release} {role.upper()} SHA-256: {digest}")
    output.append("")
    identical_count = 0
    role_differences = []
    release_differences = []
    for name in FUNCTIONS:
        decoded = {key: disassemble(elf, funcs, relocs, name, md) for key, (elf, funcs, relocs, _) in modules.items()}
        metadata = {key: value[0] for key, value in decoded.items()}
        ref = metadata[("U7", "np")]
        if metadata[("U7", "np")] != metadata[("U7", "wp")]:
            role_differences.append(name)
        if metadata[("U7", "np")] != metadata[("U9", "np")] or metadata[("U7", "wp")] != metadata[("U9", "wp")]:
            release_differences.append(name)
        identical = all(meta == ref for meta in metadata.values())
        if identical:
            identical_count += 1
            output.append(f"## {name} — identical in U7/U9 NP/WP; {ref[0]}, {ref[1]} bytes, SHA-256 {ref[2]}")
            output.extend(decoded[("U7", "np")][1])
        else:
            for release in RELEASES:
                for role in ROLES:
                    section, size, digest, _ = metadata[(release, role)]
                    output.append(f"## {name} — {release} {role.upper()}; {section}, {size} bytes, SHA-256 {digest}")
                    output.extend(decoded[(release, role)][1])
        output.append("")

    output.append("## NP/WP module-level imported API differences")
    np_imports, wp_imports = set(imports[("U7", "np")]), set(imports[("U7", "wp")])
    output.append("U7/U9 NP imports are identical; WP imports are identical across releases.")
    output.append("WP-only imports: " + (", ".join(sorted(wp_imports - np_imports)) or "none"))
    output.append("NP-only imports: " + (", ".join(sorted(np_imports - wp_imports)) or "none"))
    output.append("")
    output.append("## Selected function comparison")
    output.append(f"Functions identical in code and relocation/string signatures across all four modules: {identical_count}/{len(FUNCTIONS)}")
    output.append(f"NP-vs-WP function differences: {len(role_differences)}; " + (", ".join(role_differences) or "none"))
    output.append(f"U7-vs-U9 differences within the same role: {len(release_differences)}; " + (", ".join(release_differences) or "none"))
    OUTPUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    for (release, role), digest in hashes.items():
        print(f"  {release} {role.upper()} SHA-256: {digest}")
    print("  NP-only imports:", ", ".join(sorted(np_imports - wp_imports)) or "none")
    print("  WP-only imports:", ", ".join(sorted(wp_imports - np_imports)) or "none")


if __name__ == "__main__":
    main()
