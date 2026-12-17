#!/usr/bin/env python3
"""List likely kernel/BSP source and build-description files in U7/U9 rootfs tarballs."""
from __future__ import annotations

from pathlib import PurePosixPath
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ("U7", "U9")
SOURCE_SUFFIXES = {".c", ".h", ".S", ".s", ".dts", ".dtsi", ".config", ".mk", ".patch"}
BUILD_BASENAMES = {"Makefile", "Kconfig", "Config.in"}
OUTPUT = ROOT / "analysis/build-source-probe.txt"


def is_source_candidate(path: str) -> bool:
    item = PurePosixPath(path)
    return (
        item.name in BUILD_BASENAMES
        or item.name == ".config"
        or item.name.startswith((".config.", "Kconfig."))
        or item.suffix in SOURCE_SUFFIXES
    )


def main() -> None:
    lines = [
        "# Rootfs kernel/BSP source-candidate scan",
        "# Scope: archived U7/U9 rootfs file members only; this is not a search of external vendor archives.",
        "# Candidate suffixes: " + ", ".join(sorted(SOURCE_SUFFIXES | BUILD_BASENAMES)),
        "",
    ]
    for release in RELEASES:
        archive = ROOT / "analysis/rootfs" / f"{release}-rootfs.tar.gz"
        with tarfile.open(archive, "r:gz") as tf:
            paths = sorted(member.name.removeprefix("./") for member in tf.getmembers()
                           if member.isfile() and is_source_candidate(member.name.removeprefix("./")))
        lines.append(f"{release}: source/build candidates={len(paths)}")
        lines.extend(f"  {path}" for path in paths)
        if not paths:
            lines.append("  (none found)")
        lines.append("")
    lines.extend(
        (
            "Interpretation: no files matching this explicit candidate list were found in either archived rootfs.",
            "This does not establish whether source/BSP material exists outside the firmware images.",
        )
    )
    OUTPUT.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    for release in RELEASES:
        prefix = f"{release}: source/build candidates="
        print("  " + next(line for line in lines if line.startswith(prefix)))


if __name__ == "__main__":
    main()
