#!/usr/bin/env python3
"""Compare paired U7/U9 raw NP/WP kernels and report exact differing ranges."""
from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("NP", "WP")
OUTPUT = ROOT / "analysis/kernel-payload-comparison.txt"
CONTEXT = 32


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def differing_runs(left: bytes, right: bytes) -> list[tuple[int, int]]:
    if len(left) != len(right):
        raise ValueError(f"payload lengths differ: {len(left)} != {len(right)}")
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for offset, (a, b) in enumerate(zip(left, right)):
        if a != b and start is None:
            start = offset
        elif a == b and start is not None:
            runs.append((start, offset))
            start = None
    if start is not None:
        runs.append((start, len(left)))
    return runs


def printable(data: bytes) -> str:
    return "".join(chr(byte) if 0x20 <= byte < 0x7F else "." for byte in data)


def main() -> None:
    lines = [
        "# U7/U9 raw kernel byte comparison",
        "# Static byte comparison only; differences are not assumed to be semantically harmless.",
        "",
    ]
    for role in ROLES:
        u7_path = ROOT / "analysis/extracted" / f"U7_uImage{role}.kernel.bin"
        u9_path = ROOT / "analysis/extracted" / f"U9_uImage{role}.kernel.bin"
        u7, u9 = u7_path.read_bytes(), u9_path.read_bytes()
        runs = differing_runs(u7, u9)
        diff_bytes = sum(end - start for start, end in runs)
        lines.extend(
            (
                f"## {role}",
                f"U7: bytes={len(u7)} sha256={digest(u7)}",
                f"U9: bytes={len(u9)} sha256={digest(u9)}",
                f"different_bytes={diff_bytes} contiguous_runs={len(runs)} byte_identical={'yes' if not runs else 'no'}",
            )
        )
        for number, (start, end) in enumerate(runs, 1):
            left_context = max(0, start - CONTEXT)
            right_context = min(len(u7), end + CONTEXT)
            lines.extend(
                (
                    f"### run {number}: [0x{start:x}, 0x{end:x}) length={end-start}",
                    f"U7 differing bytes: {u7[start:end].hex(' ')}",
                    f"U9 differing bytes: {u9[start:end].hex(' ')}",
                    f"U7 context [0x{left_context:x},0x{right_context:x}): {printable(u7[left_context:right_context])!r}",
                    f"U9 context [0x{left_context:x},0x{right_context:x}): {printable(u9[left_context:right_context])!r}",
                )
            )
        lines.append("")
    lines.extend(
        (
            "Interpretation boundary: the listed ranges/context show where bytes differ, not whether every change is metadata-only.",
            "The report does not prove kernel behavior, source equivalence, build-option equivalence, or compatibility.",
        )
    )
    OUTPUT.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    for role in ROLES:
        u7 = (ROOT / "analysis/extracted" / f"U7_uImage{role}.kernel.bin").read_bytes()
        u9 = (ROOT / "analysis/extracted" / f"U9_uImage{role}.kernel.bin").read_bytes()
        runs = differing_runs(u7, u9)
        print(f"  {role}: {sum(end-start for start, end in runs)} differing bytes in {len(runs)} runs")


if __name__ == "__main__":
    main()
