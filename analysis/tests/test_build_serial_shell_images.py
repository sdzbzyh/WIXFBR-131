#!/usr/bin/env python3
"""Regression tests for the offline serial-shell image builder."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ANALYSIS_DIR))

import build_serial_shell_images as builder  # noqa: E402


class SquashfsSuperblockTests(unittest.TestCase):
    @staticmethod
    def superblock(*, bytes_used: int = 96) -> bytes:
        data = bytearray(96)
        data[:4] = b"hsqs"
        data[4:8] = (795).to_bytes(4, "little")
        data[8:12] = (1_370_572_470).to_bytes(4, "little")
        data[12:16] = (131_072).to_bytes(4, "little")
        data[20:22] = (2).to_bytes(2, "little")
        data[28:30] = (4).to_bytes(2, "little")
        data[30:32] = (0).to_bytes(2, "little")
        data[40:48] = bytes_used.to_bytes(8, "little")
        return bytes(data)

    def test_accepts_expected_legacy_lzma_filesystem_fields(self) -> None:
        fields = builder.squashfs_fields(self.superblock())
        self.assertEqual(fields["inodes"], 795)
        self.assertEqual(fields["compression_id"], 2)
        self.assertEqual(fields["block_size"], 131_072)

    def test_rejects_tail_overlap_and_bad_compression(self) -> None:
        with self.assertRaisesRegex(ValueError, "overlap"):
            builder.squashfs_fields(self.superblock() + b"\0" * builder.PRESERVE_FROM)
        bad = bytearray(self.superblock())
        bad[20:22] = (4).to_bytes(2, "little")
        with self.assertRaisesRegex(ValueError, "LZMA"):
            builder.squashfs_fields(bytes(bad))


class InittabPatchTests(unittest.TestCase):
    def test_patch_only_accepts_known_template_and_preserves_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "etc").mkdir()
            (root / "etc/inittab").write_bytes(builder.ORIGINAL_INITTAB)
            (root / "etc/inittab_shell").write_bytes(builder.SHELL_INITTAB)
            (root / "etc/inittab").chmod(0o640)
            builder.patch_inittab(root)
            self.assertEqual((root / "etc/inittab").read_bytes(), builder.SHELL_INITTAB)
            self.assertEqual((root / "etc/inittab").stat().st_mode & 0o777, 0o640)

    def test_patch_refuses_unexpected_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "etc").mkdir()
            (root / "etc/inittab").write_bytes(b"unexpected\n")
            (root / "etc/inittab_shell").write_bytes(builder.SHELL_INITTAB)
            with self.assertRaisesRegex(ValueError, "unexpected"):
                builder.patch_inittab(root)


if __name__ == "__main__":
    unittest.main()
