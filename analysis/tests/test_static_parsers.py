#!/usr/bin/env python3
"""Small offline regression tests for firmware container parsing helpers."""
from __future__ import annotations

import gzip
import sys
import unittest
import zlib
from pathlib import Path

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ANALYSIS_DIR))

import compare_kernel_payloads  # noqa: E402
import extract_uimages  # noqa: E402
import inspect_images  # noqa: E402
import probe_build_sources  # noqa: E402


class BuildSourceProbeTests(unittest.TestCase):
    def test_source_and_build_candidates_are_matched_by_name_or_suffix(self) -> None:
        for path in ("kernel/.config", "kernel/.config.old", "arch/mips/Makefile",
                     "arch/mips/Kconfig.cpu", "arch/mips/board.dts", "driver.c", "include/linux/device.h"):
            with self.subTest(path=path):
                self.assertTrue(probe_build_sources.is_source_candidate(path))
        self.assertFalse(probe_build_sources.is_source_candidate("etc/network/interfaces"))


class ImageInspectionTests(unittest.TestCase):
    def test_entropy_empty_and_uniform_inputs(self) -> None:
        self.assertEqual(inspect_images.entropy(b""), 0.0)
        self.assertEqual(inspect_images.entropy(b"\x00" * 64), 0.0)
        self.assertEqual(inspect_images.entropy(bytes(range(256))), 8.0)

    def test_squashfs_probe_rejects_truncated_or_wrong_magic(self) -> None:
        self.assertEqual(inspect_images.squashfs_fields(b"hsqs"), {"magic_matches_squashfs_le": True})
        self.assertEqual(inspect_images.squashfs_fields(b"nope"), {"magic_matches_squashfs_le": False})

    def test_squashfs_probe_decodes_packed_root_reference(self) -> None:
        data = bytearray(96)
        data[:4] = b"hsqs"
        data[4:8] = (42).to_bytes(4, "little")
        data[8:12] = (1_600_000_000).to_bytes(4, "little")
        data[12:16] = (131_072).to_bytes(4, "little")
        data[20:22] = (2).to_bytes(2, "little")
        data[28:30] = (4).to_bytes(2, "little")
        data[30:32] = (0).to_bytes(2, "little")
        root_ref = (0x1234 << 16) | 0x5678
        data[32:40] = root_ref.to_bytes(8, "little")
        data[40:48] = (0x1000).to_bytes(8, "little")

        fields = inspect_images.squashfs_fields(bytes(data))
        self.assertEqual(fields["root_inode_reference_packed"], root_ref)
        self.assertEqual(fields["root_inode_metadata_block_offset"], 0x1234)
        self.assertEqual(fields["root_inode_offset_within_metadata_block"], 0x5678)
        self.assertTrue(fields["root_inode_block_exceeds_bytes_used"])
        self.assertFalse(fields["superblock_claimed_data_fits_file"])

    def test_common_spans_are_capped_at_shorter_input(self) -> None:
        spans = inspect_images.common_spans(b"prefix-" + b"A" * 10 + b"-extra", b"prefix-" + b"A" * 10, minimum=4)
        self.assertEqual(spans, [{"start": 0, "end_exclusive": 17, "length": 17}])

    def test_common_spans_report_trailing_and_empty_ranges(self) -> None:
        self.assertEqual(inspect_images.common_spans(b"same", b"same", minimum=4),
                         [{"start": 0, "end_exclusive": 4, "length": 4}])
        self.assertEqual(inspect_images.common_spans(b"abcd", b"wxyz", minimum=1), [])
        self.assertEqual(inspect_images.common_spans(b"", b"", minimum=1), [])


class KernelComparisonTests(unittest.TestCase):
    def test_differing_runs_are_half_open_and_contiguous(self) -> None:
        self.assertEqual(compare_kernel_payloads.differing_runs(b"abcXXdefY", b"abcZZdefQ"), [(3, 5), (8, 9)])
        self.assertEqual(compare_kernel_payloads.differing_runs(b"same", b"same"), [])

    def test_differing_runs_reject_different_lengths(self) -> None:
        with self.assertRaises(ValueError):
            compare_kernel_payloads.differing_runs(b"short", b"longer")


class UImageInspectionTests(unittest.TestCase):
    @staticmethod
    def make_valid_candidate() -> bytes:
        payload = b"synthetic gzip payload"
        fields = (0x27051956, 0, 1_600_000_000, len(payload), 0x9E700000,
                  0x9E700000, zlib.crc32(payload) & 0xFFFFFFFF, 5, 5, 2, 1,
                  b"test image".ljust(32, b"\0"))
        header = bytearray(extract_uimages.HEADER.pack(*fields))
        header[4:8] = (zlib.crc32(header) & 0xFFFFFFFF).to_bytes(4, "big")
        return bytes(header) + payload

    def test_candidate_requires_header_and_payload_crc(self) -> None:
        valid = self.make_valid_candidate()
        parsed = extract_uimages.parse_candidate(valid, 0)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["payload"], b"synthetic gzip payload")
        self.assertEqual(parsed["load"], 0x9E700000)

        bad_header = bytearray(valid)
        bad_header[8] ^= 1
        self.assertIsNone(extract_uimages.parse_candidate(bytes(bad_header), 0))

        bad_payload = bytearray(valid)
        bad_payload[-1] ^= 1
        self.assertIsNone(extract_uimages.parse_candidate(bytes(bad_payload), 0))

    def test_candidate_rejects_out_of_bounds_header(self) -> None:
        self.assertIsNone(extract_uimages.parse_candidate(b"short", 0))
        self.assertIsNone(extract_uimages.parse_candidate(b"x" * 128, -1))

    def test_decompress_payload_rejects_malformed_gzip(self) -> None:
        self.assertEqual(extract_uimages.decompress_payload(gzip.compress(b"kernel")), b"kernel")
        self.assertIsNone(extract_uimages.decompress_payload(b"not gzip"))

    def test_magic_scanner_finds_adjacent_candidates(self) -> None:
        marker = extract_uimages.MAGIC
        data = b"x" + marker + marker + b"z"
        self.assertEqual(list(extract_uimages.all_magic_offsets(data)), [1, 5])

    def test_kernel_version_extracts_one_line_and_caps_length(self) -> None:
        raw = b"prefix Linux version 2.6.29.4 (builder) #1\nrest"
        self.assertEqual(extract_uimages.kernel_version(raw), "Linux version 2.6.29.4 (builder) #1")
        self.assertIsNone(extract_uimages.kernel_version(b"no banner here"))
        self.assertLessEqual(len(extract_uimages.kernel_version(b"Linux version " + b"x" * 500) or ""), 214)


if __name__ == "__main__":
    unittest.main()
