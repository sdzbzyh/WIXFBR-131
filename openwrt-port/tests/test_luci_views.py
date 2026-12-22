"""Regression checks for the WIXFBR-131 LuCI custom views."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEWS = ROOT / "openwrt-port/web/luci/files/www/luci-static/resources/view/wixfbr131"


class DeviceStatusView(unittest.TestCase):
    def test_uses_rpcd_instead_of_removed_cgi(self):
        src = (VIEWS / "status.js").read_text(encoding="utf-8")
        self.assertIn("object: 'file', method: 'read'", src)
        self.assertIn("/proc/mtd", src)
        self.assertIn("/proc/meminfo", src)
        self.assertNotIn("object: 'system'", src)
        self.assertNotIn("/cgi-bin/ubk/", src)
        self.assertNotIn("gate", src)
        self.assertIn("/proc/mtd", src)


class BootloaderGuidance(unittest.TestCase):
    def test_no_false_power_on_window_or_implicit_go_address(self):
        src = (VIEWS / "ubootkit.js").read_text(encoding="utf-8")
        self.assertIn("go 0x9E000000", src)
        self.assertIn("不是每次上电都会自动开放", src)
        self.assertIn("不会改写厂商 U-Boot 分区", src)
        self.assertNotIn("go（串口", src)


if __name__ == "__main__":
    unittest.main()
