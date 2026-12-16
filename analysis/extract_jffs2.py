#!/usr/bin/env python3
"""Extract and compare the nested OpenWMX JFFS2 images in U7/U9 rootfs archives.

Requires: pip install -r analysis/requirements-analysis.txt
The firmware is parsed only; no extracted program is executed.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    (release, f"boot/openwmx_Ulysses_{variant}.jffs2")
    for release in ("U7", "U9")
    for variant in ("SPANISH", "MXIC")
]
OUTPUT = ROOT / "analysis" / "nested" / "openwmx"
MANIFEST = ROOT / "analysis" / "nested" / "openwmx-manifest.json"


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_manifest(root: Path) -> tuple[str, list[dict]]:
    h = hashlib.sha256()
    entries = []
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        st = path.lstat()
        record = {"path": rel, "mode": f"{st.st_mode & 0o7777:04o}"}
        h.update(rel.encode() + b"\0" + record["mode"].encode() + b"\0")
        if path.is_symlink():
            target = os.readlink(path)
            record.update(type="symlink", target=target)
            h.update(b"symlink\0" + target.encode() + b"\0")
        elif path.is_dir():
            record["type"] = "directory"
            h.update(b"directory\0")
        elif path.is_file():
            record.update(type="file", size=st.st_size, sha256=file_hash(path))
            h.update(b"file\0" + bytes.fromhex(record["sha256"]))
        else:
            record["type"] = "other"
            h.update(b"other\0")
        entries.append(record)
    return h.hexdigest(), entries


def main() -> None:
    if not shutil.which("jefferson"):
        raise SystemExit("jefferson not found; install analysis/requirements-analysis.txt")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    extracted = []
    with tempfile.TemporaryDirectory(prefix="wixfbr-jffs2-") as tmp:
        temp = Path(tmp)
        for release, inner_path in SOURCES:
            archive_path = ROOT / "analysis" / "rootfs" / f"{release}-rootfs.tar.gz"
            with tarfile.open(archive_path, "r:gz") as tf:
                member_name = "./" + inner_path
                member = tf.getmember(member_name)
                raw = tf.extractfile(member).read()
            label = f"{release}_{Path(inner_path).stem}"
            input_path = temp / f"{label}.jffs2"
            dest = temp / label
            input_path.write_bytes(raw)
            result = subprocess.run(
                ["jefferson", "-d", str(dest), str(input_path)],
                check=False, capture_output=True, text=True,
            )
            if result.returncode != 0:
                raise SystemExit(f"jefferson failed for {label}: {result.stderr[-2000:]}")
            tree_hash, entries = tree_manifest(dest)
            extracted.append({
                "source": f"{release}-rootfs.tar.gz:{inner_path}",
                "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                "extracted_tree_sha256": tree_hash,
                "entry_count": len(entries), "entries": entries,
                "log_tail": result.stdout.splitlines()[-8:],
                "extracted_path": dest,
            })
        hashes = {item["extracted_tree_sha256"] for item in extracted}
        if len(hashes) != 1:
            raise SystemExit("Nested JFFS2 filesystems differ; refusing to collapse them into one tree")
        if OUTPUT.exists() or OUTPUT.is_symlink():
            if OUTPUT.is_dir() and not OUTPUT.is_symlink():
                shutil.rmtree(OUTPUT)
            else:
                OUTPUT.unlink()
        shutil.copytree(extracted[0]["extracted_path"], OUTPUT, symlinks=True)
        manifest = {
            "scope": "all four nested OpenWMX JFFS2 filesystems parsed and compared; no execution",
            "tool": "jefferson 0.4.8",
            "canonical_tree": str(OUTPUT.relative_to(ROOT)),
            "all_four_tree_hashes_match": True,
            "tree_sha256": next(iter(hashes)),
            "source_images": [
                {k: v for k, v in item.items() if k not in {"entries", "extracted_path"}}
                for item in extracted
            ],
            "canonical_entries": extracted[0]["entries"],
        }
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Extracted and compared {len(SOURCES)} JFFS2 images")
    print(f"All inner trees match: {manifest['tree_sha256']}")
    print(f"Files written to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
