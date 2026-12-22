"""Telnet is a diagnostic risk; absence of UCI state must keep it disabled."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RC = ROOT / "openwrt-port/overlay/etc/openwrt.rc"
UBOOTKIT = ROOT / "openwrt-port/web/luci/files/etc/config/ubootkit"


class TelnetFailClosed(unittest.TestCase):
    def test_rc_requires_explicit_enable(self):
        src = RC.read_text(encoding="utf-8")
        start = src.index("telnet_enabled() {")
        end = src.index("\n}", start) + 2
        body = src[start:end]
        self.assertIn('[ "$t" = "1" ] && echo 1 || echo 0', body)
        self.assertNotIn('[ "$t" = "0" ] && echo 0 || echo 1', body)

    def test_seeded_default_is_off(self):
        src = UBOOTKIT.read_text(encoding="utf-8")
        self.assertIn("config ubootkit 'diag'", src)
        self.assertIn("option telnet '0'", src)


if __name__ == "__main__":
    unittest.main()
