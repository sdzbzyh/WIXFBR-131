"""Integrity lock for the user-confirmed v7.15 rootfs rollback candidate."""
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECOVERY = ROOT / "artifacts/openwrt-u7/recovery/U7-openwrt-rootfs-v7.15-known-good.bin"
EXPECTED_SIZE = 11_051_008
EXPECTED_SHA256 = "f260d9edf0ef00cb0fdf90b77c22847be44e377676b4343ebddf105aeb568780"


class KnownGoodV715Rootfs(unittest.TestCase):
    def test_artifact_integrity_and_squashfs_signature(self):
        data = RECOVERY.read_bytes()
        self.assertEqual(len(data), EXPECTED_SIZE)
        self.assertEqual(hashlib.sha256(data).hexdigest(), EXPECTED_SHA256)
        self.assertEqual(data[:4], b"hsqs")

    def test_documented_scope(self):
        readme = RECOVERY.with_name("README.md").read_text(encoding="utf-8")
        self.assertIn("rootfs only", readme)
        self.assertIn("16 MiB programmer image", readme)
        self.assertIn("whole-chip programmer", readme)


if __name__ == "__main__":
    unittest.main()
