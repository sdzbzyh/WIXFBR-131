#!/usr/bin/env python3
"""LuCI ucode 模板修补回归锁（2026-12-19 定谳）。

实机病：无 procd → 无 'system' ubus 对象 → ubus.call('system','board')=null →
themes/bootstrap/header.ut 的 boardinfo.hostname 抛 "left-hand side expression
is null"（host ucode 全链复现+验修全绿）。另一处上游笔误 sysauth.ut 的
https_port→https_ports（listen_https 为串时登录页崩）。
overlay 修补件经 assemble_image.py 的 overlay 优先规则压过 web 切片原件。
"""
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TPL = (REPO_ROOT / "openwrt-port" / "overlay" / "usr" / "share" / "ucode"
       / "luci" / "template")


class HeaderNullSafety(unittest.TestCase):
    def setUp(self):
        self.header = (TPL / "themes" / "bootstrap" / "header.ut").read_text(
            encoding="utf-8")

    def test_boardinfo_optional_chained(self):
        self.assertNotIn("boardinfo.hostname", self.header.replace("boardinfo?.hostname", ""))
        self.assertIn("boardinfo?.hostname ?? '?'", self.header)
        self.assertIn("boardinfo?.rootfs_type", self.header)

    def test_boardinfo_sites_covered(self):
        # 原件恰 3 处 boardinfo.* 访问点，修补后须全部可空
        bare = re.findall(r"boardinfo\?\.", self.header)
        self.assertEqual(len(bare), 3, f"boardinfo 访问点应恰 3 处可空，得 {len(bare)}")


class SysauthTypoFix(unittest.TestCase):
    def test_https_ports_typo_fixed(self):
        s = (TPL / "sysauth.ut").read_text(encoding="utf-8")
        self.assertIn("split(https_ports, /", s)
        self.assertNotIn("split(https_port, /", s)


class OverlayPrecedence(unittest.TestCase):
    def test_assembler_overlay_wins_over_slice(self):
        src = (REPO_ROOT / "openwrt-port" / "build" / "assemble_image.py").read_text(
            encoding="utf-8")
        self.assertIn("overlay_files", src)
        self.assertIn("if rel in overlay_files:", src)


if __name__ == "__main__":
    unittest.main()
