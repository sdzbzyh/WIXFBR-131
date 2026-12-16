#!/usr/bin/env python3
"""Statically map msg_center's RT3052 iNIC startup/configuration path."""
from __future__ import annotations

from io import BytesIO
import hashlib
from pathlib import Path
import tarfile

from capstone import CS_ARCH_MIPS, CS_MODE_BIG_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ("U7", "U9")
FUNCTIONS = ("do_wifi_proc", "do_wifi_conf_changed")
OUTPUT = ROOT / "analysis/wifi-startup-disassembly.txt"


def read_member(release: str, name: str) -> bytes:
    path = ROOT / "analysis/rootfs" / f"{release}-rootfs.tar.gz"
    with tarfile.open(path, "r:gz") as archive:
        member = next((m for m in archive.getmembers() if m.name == name), None)
        if member is None or not member.isfile():
            raise FileNotFoundError(f"regular file {name} missing from {path}")
        stream = archive.extractfile(member)
        if stream is None:
            raise FileNotFoundError(name)
        return stream.read()


def c_string(elf, address: int) -> str | None:
    for section in elf.iter_sections():
        begin, end = int(section.header.sh_addr), int(section.header.sh_addr + section.header.sh_size)
        if section.header.sh_type == "SHT_NOBITS" or not begin <= address < end:
            continue
        data = section.data()
        offset = address - begin
        stop = data.find(b"\0", offset)
        raw = data[offset : stop if stop >= 0 else len(data)]
        if raw and all(byte == 9 or 0x20 <= byte < 0x7f for byte in raw):
            return raw.decode("ascii", "replace")
    return None


def function_map(elf):
    symtab = elf.get_section_by_name(".symtab") or elf.get_section_by_name(".dynsym")
    if symtab is None:
        raise SystemExit("No ELF symbol table found")
    return {s.name: s for s in symtab.iter_symbols() if s.name and s["st_info"]["type"] == "STT_FUNC" and s.entry.st_shndx != "SHN_UNDEF"}


def disassemble_function(elf, symbol, md):
    section = elf.get_section(int(symbol.entry.st_shndx))
    start, size = int(symbol.entry.st_value), int(symbol.entry.st_size)
    offset = start - int(section.header.sh_addr)
    body = section.data()[offset : offset + size]
    states: dict[str, int] = {}
    refs: list[tuple[int, int, str]] = []
    lines = []
    for insn in md.disasm(body, start):
        ops = insn.operands
        if insn.mnemonic == "lui" and len(ops) >= 2:
            states[insn.reg_name(ops[0].reg)] = (ops[1].imm & 0xffff) << 16
        elif insn.mnemonic in ("addiu", "ori") and len(ops) >= 3:
            dst, src = insn.reg_name(ops[0].reg), insn.reg_name(ops[1].reg)
            imm = ops[2].imm
            if src in states:
                value = states[src] + imm if insn.mnemonic == "addiu" else states[src] | imm
                value &= 0xffffffff
                states[dst] = value
                literal = c_string(elf, value)
                if literal:
                    refs.append((insn.address, value, literal))
        elif insn.mnemonic == "move" and len(ops) >= 2:
            dst, src = insn.reg_name(ops[0].reg), insn.reg_name(ops[1].reg)
            if src in states:
                states[dst] = states[src]
        line = f"{insn.address:08x}: {insn.mnemonic:9} {insn.op_str}".rstrip()
        for address, value, literal in refs[-2:]:
            if address == insn.address:
                line += f"    # string @ {value:#010x}: {literal!r}"
        lines.append(line)
    return hashlib.sha256(body).hexdigest(), refs, lines


def main() -> None:
    images = {release: read_member(release, "./bin/msg_center") for release in RELEASES}
    digests = {release: hashlib.sha256(data).hexdigest() for release, data in images.items()}
    if images["U7"] != images["U9"]:
        raise SystemExit("U7/U9 msg_center binaries differ; review comparison before relying on one disassembly")

    elf = ELFFile(BytesIO(images["U7"]))
    if elf.elfclass != 32 or elf.little_endian or elf.header.e_machine != "EM_MIPS":
        raise SystemExit("Expected 32-bit big-endian MIPS msg_center")
    functions = function_map(elf)
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN)
    md.detail = True
    output = [
        "# Static MIPS32 big-endian disassembly: /bin/msg_center Wi-Fi startup path",
        "# U7 and U9 msg_center files are byte-identical; executable was never run.",
        f"# SHA-256: {digests['U7']}",
        "# Strings are annotated when a function constructs a pointer into an ELF data section.",
        "",
    ]
    for name in FUNCTIONS:
        if name not in functions:
            raise SystemExit(f"Missing function {name}")
        symbol = functions[name]
        digest, refs, lines = disassemble_function(elf, symbol, md)
        output.append(f"## {name} — VA {int(symbol.entry.st_value):#010x}, {int(symbol.entry.st_size)} bytes, SHA-256 {digest}")
        output.extend(lines)
        output.append("### Referenced string literals")
        seen = set()
        for address, value, literal in refs:
            if literal not in seen:
                output.append(f"- {address:#010x} -> {value:#010x}: `{literal}`")
                seen.add(literal)
        output.append("")

    output.append("## Related rootfs artifacts")
    archive_path = ROOT / "analysis/rootfs/U7-rootfs.tar.gz"
    with tarfile.open(archive_path, "r:gz") as archive:
        for name in ("./bin/wifi_eeprom", "./bin/wifi_default.sh", "./etc/conf/user/wifi.conf", "./etc/Wireless/RT3052/iNIC_e2p.bin", "./etc/Wireless/RT3052/iNIC_e2p.bin_default"):
            member = next((m for m in archive.getmembers() if m.name == name), None)
            if member is None:
                output.append(f"- {name}: absent")
            elif member.issym():
                output.append(f"- {name}: symlink -> `{member.linkname}`")
            elif member.isfile():
                stream = archive.extractfile(member)
                data = stream.read() if stream else b""
                output.append(f"- {name}: {len(data)} bytes, SHA-256 `{hashlib.sha256(data).hexdigest()}`")
            else:
                output.append(f"- {name}: non-regular tar member")
    OUTPUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(f"  U7/U9 msg_center SHA-256: {digests['U7']}")
    for name in FUNCTIONS:
        digest, refs, _ = disassemble_function(elf, functions[name], md)
        print(f"  {name}: {int(functions[name].entry.st_size)} bytes, {len(refs)} string references, SHA-256 {digest}")


if __name__ == "__main__":
    main()
