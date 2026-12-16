#!/usr/bin/env python3
"""Extract compact ELF/kernel-module metadata from committed rootfs archives."""
from __future__ import annotations

import hashlib
import json
import tarfile
from pathlib import Path

from elftools.elf.elffile import ELFFile
from elftools.elf.sections import SymbolTableSection

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = {name: ROOT / "analysis" / "rootfs" / f"{name}-rootfs.tar.gz" for name in ("U7", "U9")}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inspect(path: str, data: bytes) -> dict:
    from io import BytesIO
    elf = ELFFile(BytesIO(data))
    info = {
        "path": path, "size": len(data), "sha256": digest(data),
        "elf_class": elf.elfclass, "endian": "little" if elf.little_endian else "big",
        "type": elf.header.e_type, "machine": elf.header.e_machine,
        "flags": int(elf.header.e_flags), "entry": int(elf.header.e_entry),
        "interpreter": None, "needed": [], "soname": None, "modinfo": {},
        "sections": [], "defined_symbols": [], "undefined_symbols": [],
    }
    dyn = elf.get_section_by_name(".dynamic")
    if dyn:
        for tag in dyn.iter_tags():
            if tag.entry.d_tag == "DT_NEEDED":
                info["needed"].append(tag.needed)
            elif tag.entry.d_tag == "DT_SONAME":
                info["soname"] = tag.soname
    for seg in elf.iter_segments():
        if seg.header.p_type == "PT_INTERP":
            info["interpreter"] = seg.get_interp_name()
    for sec in elf.iter_sections():
        if sec.name == ".modinfo":
            for raw in sec.data().split(b"\0"):
                if b"=" in raw:
                    key, value = raw.split(b"=", 1)
                    info["modinfo"].setdefault(key.decode("ascii", "replace"), []).append(value.decode("ascii", "replace"))
        if sec.name in (".text", ".rodata", ".data", ".bss", "__versions"):
            info["sections"].append({"name": sec.name, "size": int(sec.header.sh_size), "flags": int(sec.header.sh_flags)})
        if isinstance(sec, SymbolTableSection):
            for symbol in sec.iter_symbols():
                if symbol.name and symbol.entry.st_shndx != "SHN_UNDEF":
                    info["defined_symbols"].append(symbol.name)
                elif symbol.name:
                    info["undefined_symbols"].append(symbol.name)
    info["defined_symbols"] = sorted(set(info["defined_symbols"]))
    info["undefined_symbols"] = sorted(set(info["undefined_symbols"]))
    return info


def main() -> None:
    reports = {}
    for release, archive in ARCHIVES.items():
        files = []
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf.getmembers():
                if member.isfile():
                    stream = tf.extractfile(member)
                    head = stream.read(4)
                    if head == b"\x7fELF":
                        data = head + stream.read()
                        files.append(inspect(member.name.removeprefix("./"), data))
        reports[release] = files
    output = {
        "scope": "ELF metadata only; firmware executables were not run",
        "tool": {"pyelftools": "0.33"},
        "releases": {name: {"elf_count": len(items), "files": items} for name, items in reports.items()},
    }
    out = ROOT / "analysis" / "elf-inventory.json"
    out.write_text(json.dumps(output, indent=2) + "\n")
    for release, items in reports.items():
        print(release, len(items), "ELFs")
        print("  types", {kind: sum(1 for x in items if x['type'] == kind) for kind in sorted({x['type'] for x in items})})
        print("  interpreters", sorted({x['interpreter'] for x in items if x['interpreter']}))
        print("  module vermagic", sorted({v for x in items for v in x['modinfo'].get('vermagic', [])}))
        print("  userspace dynlinkers", sorted({x['interpreter'] for x in items if x['interpreter']}))
    print(f"Wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
