"""Keep ubusd, rpcd and uhttpd on libubus' compiled-in socket path."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OVERLAY = ROOT / "openwrt-port/overlay"
SOCKET = "/var/run/ubus/ubus.sock"


class UbusSocketConsistency(unittest.TestCase):
    def test_openwrt_rc_uses_one_default_socket(self):
        rc = (OVERLAY / "etc/openwrt.rc").read_text(encoding="utf-8")
        cfg = (OVERLAY / "etc/config/rpcd").read_text(encoding="utf-8")
        self.assertIn("UBUS_SOCK=" + SOCKET, rc)
        self.assertGreaterEqual(rc.count('"$UBUS_SOCK"'), 3)
        self.assertNotIn("export UBUS_SOCKET=", rc)
        self.assertIn("option socket " + SOCKET, cfg)
        # rpcd/uhttpd ubus clients use their compiled-in default; do not
        # launch the daemon on a second, non-default socket path.
        code = "\\n".join(line for line in rc.splitlines()
                         if not line.lstrip().startswith("#"))
        self.assertNotIn("/var/run/ubus.sock", code)


if __name__ == "__main__":
    unittest.main()
