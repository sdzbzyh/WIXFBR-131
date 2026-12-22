# -*- coding: utf-8 -*-
"""shim 声明序与 openwrt.rc 可移植性回归门（2026-12-23 实机定谳）。

dispatcher.uc 先声明后使用：session_retrieve 调 shim_lookup，两者同文件顶层，
ucode 未声明即 ReferenceError（实机：登录 'access to undeclared variable shim_lookup'）。
openwrt.rc 两处 tail（BusyBox 1.14.3 无 tail）→ sed。
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestShimScope(unittest.TestCase):
    def test_shim_declared_before_session_retrieve(self):
        p = ROOT / "overlay/usr/share/ucode/luci/dispatcher.uc"
        src = p.read_text(encoding="utf-8")
        i_lookup = src.index("function shim_lookup(sid)")
        i_create = src.index("function shim_create(user)")
        i_sess = src.index("function session_retrieve(sid, allowed_users)")
        i_rand = src.index("function randomid(num_bytes)")
        self.assertLess(i_rand, i_lookup, "randomid 须先于 shim_lookup")
        self.assertLess(i_lookup, i_sess, "shim_lookup 须先于 session_retrieve（否则运行期未声明）")
        self.assertLess(i_create, src.index("function session_setup(user, pass, path)"),
                        "shim_create 须先于 session_setup")

    def test_openwrt_rc_no_tail(self):
        p = ROOT / "overlay/etc/openwrt.rc"
        self.assertNotIn("tail", p.read_text(encoding="utf-8"),
                         "BusyBox 1.14.3 无 tail——openwrt.rc 不得使用")


if __name__ == "__main__":
    unittest.main()
