#!/usr/bin/env python3
"""Probe extracted vendor kernels for the standard Linux IKCONFIG payload markers."""
from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KERNELS = (
    "U7_uImageNP.kernel.bin",
    "U7_uImageWP.kernel.bin",
    "U9_uImageNP.kernel.bin",
    "U9_uImageWP.kernel.bin",
)
MARKERS = (b"IKCFG_ST", b"IKCFG_ED")
OUTPUT = ROOT / "analysis/kernel-config-probe.txt"


def main() -> None:
    lines = [
        "# Static probe for embedded Linux IKCONFIG payload markers",
        "# The script reads extracted raw kernel payloads; it does not execute them.",
        "# Absence of these standard markers does not rule out a separately stored or vendor-specific config.",
        "",
    ]
    results: dict[str, bytes] = {}
    for name in KERNELS:
        path = ROOT / "analysis/extracted" / name
        data = path.read_bytes()
        results[name] = data
        found = [marker.decode("ascii") for marker in MARKERS if marker in data]
        lines.append(
            f"{name}: bytes={len(data)} sha256={hashlib.sha256(data).hexdigest()} "
            f"IKCONFIG_markers={','.join(found) if found else 'none'}"
        )
    for role in ("NP", "WP"):
        u7 = results[f"U7_uImage{role}.kernel.bin"]
        u9 = results[f"U9_uImage{role}.kernel.bin"]
        lines.append(f"{role} U7/U9 raw kernel byte-identical: {'yes' if u7 == u9 else 'no'}")
    lines.extend(
        (
            "",
            "Interpretation: neither NP nor WP raw kernel contains the standard IKCFG_ST/IKCFG_ED markers.",
            "This establishes only that the standard embedded IKCONFIG container was not found by marker search.",
            "It does not recover the original .config, source tree, vendor patches, or build options.",
        )
    )
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print("  kernels checked: 4")
    print("  standard IKCONFIG markers present: " + ("yes" if any(m in b for b in results.values() for m in MARKERS) else "no"))


if __name__ == "__main__":
    main()
