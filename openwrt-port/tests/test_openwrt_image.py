"""Offline tests for the WIXFBR-131 stage-1 OpenWrt hybrid image.

Run from the repository root:

    python3 -m unittest discover -s openwrt-port/tests -v

Pure-python, no root, no external tools: the committed artifact, the
original U7.bin and the overlay directory are checked against each other
and against the constants the builder enforces.
"""
from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
IMAGE_PATH = REPO_ROOT / "artifacts" / "openwrt-u7" / "U7-openwrt-stage1.bin"
MANIFEST_PATH = REPO_ROOT / "artifacts" / "openwrt-u7" / "image-manifest.txt"
U7_PATH = REPO_ROOT / "U7.bin"
OVERLAY_DIR = REPO_ROOT / "openwrt-port" / "overlay"

PRESERVE_FROM = 0x00C00000
IMAGE_BYTES = 16 * 1024 * 1024
NEW_INITTAB = (
    b"::sysinit:/setup_np.msh\n"
    b"::sysinit:/etc/openwrt.rc\n"
    b"ttyS0::respawn:-/bin/ash\n"
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def squashfs_fields(data: bytes) -> dict[str, int]:
    return {
        "inodes": int.from_bytes(data[4:8], "little"),
        "mkfs_time": int.from_bytes(data[8:12], "little"),
        "block_size": int.from_bytes(data[12:16], "little"),
        "compression_id": int.from_bytes(data[20:22], "little"),
        "major": int.from_bytes(data[28:30], "little"),
        "minor": int.from_bytes(data[30:32], "little"),
        "bytes_used": int.from_bytes(data[40:48], "little"),
    }


class ArtifactPresent(unittest.TestCase):
    def test_artifacts_exist(self):
        self.assertTrue(IMAGE_PATH.is_file(), f"missing {IMAGE_PATH}")
        self.assertTrue(MANIFEST_PATH.is_file(), f"missing {MANIFEST_PATH}")
        self.assertTrue(U7_PATH.is_file(), f"missing {U7_PATH}")


class ImageStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = IMAGE_PATH.read_bytes()
        cls.u7 = U7_PATH.read_bytes()
        cls.fields = squashfs_fields(cls.image)
        cls.u7_fields = squashfs_fields(cls.u7)
        cls.manifest = MANIFEST_PATH.read_text(encoding="utf-8")

    def test_image_size(self):
        self.assertEqual(len(self.image), IMAGE_BYTES)
        self.assertEqual(len(self.u7), IMAGE_BYTES)

    def test_squashfs_superblock(self):
        self.assertEqual(self.image[:4], b"hsqs")
        self.assertEqual((self.fields["major"], self.fields["minor"]), (4, 0))
        self.assertEqual(self.fields["compression_id"], 2, "expected LZMA (id 2)")
        self.assertEqual(self.fields["block_size"], 131072)

    def test_bytes_used_bounds(self):
        used = self.fields["bytes_used"]
        self.assertGreaterEqual(used, 96)
        self.assertLessEqual(used, PRESERVE_FROM)
        self.assertGreaterEqual(
            used, self.u7_fields["bytes_used"],
            "rebuilt filesystem must not leave stale original bytes in the gap",
        )

    def test_preserved_tail_matches_u7(self):
        self.assertEqual(
            self.image[PRESERVE_FROM:], self.u7[PRESERVE_FROM:],
            "bytes at/after 0x00c00000 must be identical to the original U7 image",
        )

    def test_rootfs_region_differs(self):
        self.assertNotEqual(
            self.image[: self.fields["bytes_used"]],
            self.u7[: self.fields["bytes_used"]],
            "stage-1 image should differ from the original rootfs region",
        )


class ManifestConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = IMAGE_PATH.read_bytes()
        cls.u7 = U7_PATH.read_bytes()
        cls.fields = squashfs_fields(cls.image)
        cls.manifest = MANIFEST_PATH.read_text(encoding="utf-8")
        cls.kv = dict(
            re.findall(r"^([a-z0-9_]+)=(.*)$", cls.manifest, flags=re.MULTILINE)
        )

    def test_manifest_hashes(self):
        self.assertEqual(self.kv.get("output_sha256"), sha256(self.image))
        self.assertEqual(self.kv.get("source_sha256"), sha256(self.u7))
        self.assertEqual(int(self.kv.get("image_bytes", "0")), IMAGE_BYTES)

    def test_manifest_inittab(self):
        self.assertEqual(self.kv.get("inittab_sha256"), sha256(NEW_INITTAB))
        self.assertEqual(int(self.kv.get("inittab_bytes", "0")), len(NEW_INITTAB))

    def test_manifest_tail_start(self):
        tail_start = int(self.kv.get("preserved_tail_start", "0"), 16)
        self.assertEqual(tail_start % 4096, 0, "tail start must be 4K aligned")
        self.assertGreaterEqual(tail_start, self.fields["bytes_used"])
        self.assertLessEqual(tail_start, PRESERVE_FROM)
        self.assertEqual(self.image[tail_start:], self.u7[tail_start:])
        self.assertEqual(
            self.kv.get("preserved_0xc00000_to_eof_sha256"),
            sha256(self.image[PRESERVE_FROM:]),
        )

    def test_manifest_squashfs_fields(self):
        self.assertEqual(int(self.kv.get("rebuilt_squashfs_bytes_used", "0")), self.fields["bytes_used"])
        self.assertGreaterEqual(int(self.kv.get("rebuilt_squashfs_inode_count", "0")), 700)

    def test_manifest_binaries(self):
        entries = re.findall(r"^  (\S+) sha256=([0-9a-f]{64}) bytes=(\d+) e_flags=(0x[0-9a-f]+)$", self.manifest, re.MULTILINE)
        self.assertEqual(len(entries), 4, "expected jshn/ubus/uci/ubusd entries")
        for rel, digest, size, e_flags in entries:
            self.assertIn(rel, {"usr/bin/jshn", "usr/bin/ubus", "usr/bin/uci-bin", "usr/sbin/ubusd"})
            self.assertGreater(int(size), 1000)
            flags = int(e_flags, 16)
            self.assertEqual(flags & 0x0000F000, 0x1000, f"{rel}: not o32")
            self.assertEqual((flags >> 28) & 0xF, 7, f"{rel}: not MIPS32R2")

    def test_manifest_declares_no_hw_write(self):
        self.assertIn("hardware_write_performed=no", self.manifest)


class OverlaySafety(unittest.TestCase):
    """Regression guards for the files merged into the vendor rootfs."""

    def test_required_overlay_files(self):
        for rel in (
            "etc/openwrt.rc",
            "etc/banner",
            "etc/openwrt_release",
            "etc/openwrt_version",
            "etc/config/network",
            "etc/config/system",
            "etc/config/wireless",
            "etc/uci-defaults/10_wixfbr131",
            "etc/init.d/ubusd",
            "usr/bin/uci",
        ):
            self.assertTrue((OVERLAY_DIR / rel).is_file(), f"missing overlay file {rel}")

    def test_uci_wrapper(self):
        text = (OVERLAY_DIR / "usr/bin/uci").read_text(encoding="utf-8")
        self.assertIn("/usr/bin/uci-bin", text)
        self.assertIn("/mnt/jffs2/openwrt/config", text)

    def test_inittab_not_in_overlay(self):
        self.assertFalse(
            (OVERLAY_DIR / "etc/inittab").exists(),
            "the inittab patch must stay a guarded programmatic change",
        )

    def test_openwrt_rc_no_flash_writes(self):
        text = (OVERLAY_DIR / "etc/openwrt.rc").read_text(encoding="utf-8")
        # comments may name forbidden tools to document the contract; the
        # executable content must never reference them
        code = "\n".join(
            line for line in text.splitlines() if not line.lstrip().startswith("#")
        )
        for forbidden in (
            "fw_setenv", "adjust_power", "wifi_eeprom", "fwupgrade",
            "mtd write", "/dev/mtd", "setmac", "SaveExtE2P", "saveenv",
        ):
            self.assertNotIn(forbidden, code, f"openwrt.rc must not reference {forbidden!r}")

    def test_shell_scripts_have_shebang(self):
        for rel in ("etc/openwrt.rc", "etc/uci-defaults/10_wixfbr131", "etc/init.d/ubusd", "usr/bin/uci"):
            first_line = (OVERLAY_DIR / rel).read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(first_line.startswith("#!/bin/sh"), rel)


if __name__ == "__main__":
    unittest.main()
