"""Offline tests for the WIXFBR-131 OpenWrt hybrid image (v2, with web layer).

Run from the repository root:

    python3 -m unittest discover -s openwrt-port/tests -v

Pure-python, no root, no external tools: the committed artifact, the
original U7.bin, the overlay directory and the web layer sources are
checked against each other and against the constants the builder enforces.
"""
from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
IMAGE_PATH = REPO_ROOT / "artifacts" / "openwrt-u7" / "U7-openwrt.bin"
MANIFEST_PATH = REPO_ROOT / "artifacts" / "openwrt-u7" / "image-manifest.txt"
U7_PATH = REPO_ROOT / "U7.bin"
OVERLAY_DIR = REPO_ROOT / "openwrt-port" / "overlay"
WEB_DIR = REPO_ROOT / "openwrt-port" / "web"

PRESERVE_FROM = 0x00C00000
OLD_TAIL_START = 0x0089D000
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

    def test_manifest_free_region(self):
        # [OLD_TAIL_START, PRESERVE_FROM) must be verified 0xFF in the source
        self.assertIn(
            f"free_region_verified=0x{OLD_TAIL_START:08x}-0x{PRESERVE_FROM:08x} is 0xFF in source",
            self.manifest,
        )
        self.assertTrue(
            all(b == 0xFF for b in self.u7[OLD_TAIL_START:PRESERVE_FROM]),
            "source free region assumption broken",
        )
        used = self.fields["bytes_used"]
        file_len = int(self.kv.get("rebuilt_squashfs_file_bytes", str(used)))
        self.assertGreaterEqual(file_len, used)
        self.assertLessEqual(file_len, PRESERVE_FROM)
        self.assertEqual(self.image[file_len:PRESERVE_FROM], self.u7[file_len:PRESERVE_FROM],
                         "free region must stay 0xFF like the source")
        self.assertEqual(self.image[PRESERVE_FROM:], self.u7[PRESERVE_FROM:])
        self.assertEqual(
            self.kv.get("preserved_0xc00000_to_eof_sha256"),
            sha256(self.image[PRESERVE_FROM:]),
        )

    def test_manifest_squashfs_fields(self):
        self.assertEqual(int(self.kv.get("rebuilt_squashfs_bytes_used", "0")), self.fields["bytes_used"])
        self.assertGreaterEqual(int(self.kv.get("rebuilt_squashfs_inode_count", "0")), 700)

    def test_manifest_uboot_payload(self):
        """uBootKit 载荷必须随片（fs0 根 /ubkk.bin），且与载荷工程构建产物逐字节一致。"""
        self.assertEqual(self.kv.get("uboot_payload"), "ubkk.bin",
                         "16MiB 全片必须携带 ubkk.bin（一次性刷写交付）")
        payload_path = REPO_ROOT / "openwrt-port" / "uboot-payload" / "build" / "ubkk.bin"
        self.assertTrue(payload_path.is_file(), "载荷构建产物缺失")
        payload = payload_path.read_bytes()
        self.assertEqual(self.kv.get("uboot_payload_sha256"), sha256(payload),
                         "镜像内载荷与 uboot-payload/build/ubkk.bin 不一致")
        self.assertEqual(int(self.kv.get("uboot_payload_bytes", "0")), len(payload))

    def test_manifest_binaries(self):
        entries = re.findall(r"^  (\S+) sha256=([0-9a-f]{64}) bytes=(\d+) e_flags=(0x[0-9a-f]+)$", self.manifest, re.MULTILINE)
        self.assertEqual(len(entries), 6, "expected jshn/ubus/uci/ubusd/ubkform/ubkmtd entries")
        for rel, digest, size, e_flags in entries:
            self.assertIn(
                rel,
                {
                    "usr/bin/jshn", "usr/bin/ubus", "usr/bin/uci-bin", "usr/sbin/ubusd",
                    "usr/bin/ubkform", "usr/bin/ubkmtd",
                },
            )
            self.assertGreater(int(size), 1000)
            flags = int(e_flags, 16)
            self.assertEqual(flags & 0x0000F000, 0x1000, f"{rel}: not o32")
            self.assertEqual((flags >> 28) & 0xF, 5, f"{rel}: not MIPS32R1（R1 保守档契约 2026-12-18）")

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


class WebLayer(unittest.TestCase):
    """uBootKit 维护站 + CGI + LuCI 集成 + 服务层的源级回归检查。"""

    REQUIRED_ENDPOINTS = (
        "sysinfo", "version", "reboot",
        "env/list", "env/set", "env/unset", "env/reset/single", "env/reset/all", "env/restore",
        "mac/info", "mac/set",
        "network/info", "network/set", "network/reset",
        "syslog/poll",
        "webterm/cmdlist", "webterm/exec", "webterm/upload",
        "upload", "result",
        "mmc/plan", "mmc/apply", "uboot/plan", "uboot/apply",
        "boot/plan", "boot/apply",
        "repart/plan", "repart/apply", "mibib/reload",
        "api/storage", "api/systems", "api/gate", "restore/plan", "backup",
    )

    def test_cgi_endpoints_present(self):
        for ep in self.REQUIRED_ENDPOINTS:
            p = WEB_DIR / "ubootkit" / "api" / ep
            self.assertTrue(p.is_file(), f"missing CGI endpoint {ep}")
            first = p.read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(first.startswith("#!/bin/sh"), ep)

    def test_common_sh_has_gates(self):
        text = (WEB_DIR / "ubootkit" / "api" / "lib" / "common.sh").read_text(encoding="utf-8")
        for needle in ("gate_write", "gate_env", "ubootkit.main.write", "token_check"):
            self.assertIn(needle, text)

    def test_write_endpoints_are_gated(self):
        for ep in ("result", "mmc/apply", "boot/apply", "env/set", "env/unset",
                   "network/set", "webterm/upload", "restore/plan"):
            text = (WEB_DIR / "ubootkit" / "api" / ep).read_text(encoding="utf-8")
            self.assertRegex(text, r"gate_(write|env)", f"{ep} must require a gate")

    def test_locked_endpoints_explain(self):
        for ep in ("uboot/plan", "uboot/apply", "mac/set", "env/reset/all", "mibib/reload"):
            text = (WEB_DIR / "ubootkit" / "api" / ep).read_text(encoding="utf-8")
            self.assertIn("fail_json", text, ep)
            self.assertRegex(text, r"(locked|not_applicable|不可用|不适用|禁用|锁定)", ep)

    def test_lighttpd_wrapper(self):
        text = (WEB_DIR / "services" / "bin" / "lighttpd").read_text(encoding="utf-8")
        self.assertIn("lighttpd.real", text)
        self.assertIn("8080", text)
        self.assertIn("/tmp/lighttpd-8080.conf", text)
        self.assertNotIn("fwupgrade", text)

    def test_openwrt_rc_starts_web_stack(self):
        text = (OVERLAY_DIR / "etc" / "openwrt.rc").read_text(encoding="utf-8")
        for needle in ("ubusd", "rpcd", "uhttpd", "/ubus", "/cgi-bin"):
            self.assertIn(needle, text)
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        for forbidden in ("fw_setenv", "adjust_power", "wifi_eeprom", "fwupgrade",
                          "mtd write", "/dev/mtd", "setmac", "SaveExtE2P", "saveenv"):
            self.assertNotIn(forbidden, code, f"openwrt.rc must not reference {forbidden!r}")

    def test_luci_integration_files(self):
        menu = WEB_DIR / "luci" / "files" / "usr" / "share" / "luci" / "menu.d" / "luci-app-wixfbr131.json"
        self.assertTrue(menu.is_file())
        import json
        data = json.loads(menu.read_text(encoding="utf-8"))
        titles = " ".join(v.get("title", "") for v in data.values())
        self.assertIn("uBootKit", titles)
        self.assertIn("厂商", titles)
        zh = WEB_DIR / "luci" / "files" / "etc" / "uci-defaults" / "91-wixfbr131-luci-zh"
        self.assertIn("zh_cn", zh.read_text(encoding="utf-8"))
        cfg = WEB_DIR / "luci" / "files" / "etc" / "config" / "ubootkit"
        for line in cfg.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("option"):
                self.assertRegex(line, r"option \w+ '0'", "gates must default to 0")

    def test_site_builder_rewrites(self):
        import subprocess, sys, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [sys.executable, str(WEB_DIR / "build_ubootkit_site.py"),
                 "--src", str(REPO_ROOT / "openwrt-port" / "vendor" / "ubootkit-ui"),
                 "--out", tmp],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            site = Path(tmp) / "ubootkit"
            self.assertTrue((site / "index.html").is_file())
            mainjs = (site / "main.js").read_text(encoding="utf-8")
            self.assertNotIn("fetch('/sysinfo'", mainjs)
            self.assertIn("/cgi-bin/ubk/sysinfo", mainjs)
            self.assertIn("/ubootkit/settings.html", mainjs)
            html = (site / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="style.css"', html)
            self.assertNotIn('href="/style.css"', html)

class SliceBuilder(unittest.TestCase):
    """build_luci_slice.py：冲突库整族迁移（保持符号链接闭合）。"""

    def test_vendor_collision_family_relocation(self):
        import subprocess, sys, tarfile, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "rootfs"
            for d in ("lib", "usr/lib", "usr/sbin", "www/cgi-bin", "usr/share/luci/menu.d"):
                (root / d).mkdir(parents=True, exist_ok=True)
            (root / "lib/libgcc_s.so.1").write_bytes(b"A")
            (root / "lib/libz.so.1").symlink_to("libz.so.1.3.1")
            (root / "lib/libz.so.1.3.1").write_bytes(b"B")
            (root / "lib/libc.so").write_bytes(b"C")
            (root / "lib/ld-musl-mips-sf.so.1").write_bytes(b"D")
            (root / "usr/lib/libz.so").symlink_to("libz.so.1")
            (root / "usr/sbin/uhttpd").write_bytes(b"E")
            (root / "usr/sbin/uhttpd").chmod(0o755)
            (root / "www/cgi-bin/luci").write_bytes(b"#!/usr/bin/ucode\n")
            (root / "www/cgi-bin/luci").chmod(0o755)
            (root / "usr/share/luci/menu.d/x.json").write_text("{}")
            varch = tmp / "vendor.tar.gz"
            with tarfile.open(varch, "w:gz") as t:
                for name, data in (("lib/libgcc_s.so.1", b"V1"), ("usr/lib/libz.so", b"V2")):
                    p2 = tmp / name.replace("/", "_")
                    p2.write_bytes(data)
                    t.add(p2, arcname=name)
            out = tmp / "slice.tar.gz"
            r = subprocess.run(
                [sys.executable, str(REPO_ROOT / "openwrt-port/build/build_luci_slice.py"),
                 "--rootfs", str(root), "--out", str(out),
                 "--vendor-archive", str(varch), "--min-files", "5"],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            names = set(tarfile.open(out).getnames())
            self.assertIn("usr/lib/owrt-libs/libgcc_s.so.1", names)
            self.assertIn("usr/lib/owrt-libs/libz.so.1", names)
            self.assertIn("usr/lib/owrt-libs/libz.so.1.3.1", names)
            self.assertIn("usr/lib/owrt-libs/libz.so", names)
            self.assertNotIn("lib/libgcc_s.so.1", names)
            self.assertNotIn("usr/lib/libz.so", names)
            self.assertIn("lib/libc.so", names)
            self.assertIn("lib/ld-musl-mips-sf.so.1", names)


    def test_manifest_web_layer(self):
        manifest = MANIFEST_PATH.read_text(encoding="utf-8")
        kv = dict(re.findall(r"^([a-z0-9_]+)=(.*)$", manifest, flags=re.MULTILINE))
        self.assertIn("web_layer_files", kv)
        # 2026-12-18 起 /ubootkit/ 站点与 CGI 不再进镜像（误添加移除），
        # web 层只剩 LuCI 集成 + 服务脚本 + lighttpd 包装器。
        self.assertGreaterEqual(int(kv.get("web_layer_files", "0")), 10)
        self.assertIn("web_slice=", manifest)
        # v3 清单契约：站点缺席 + env-shebang 修复入账
        self.assertIn("ubootkit_site=not_shipped", manifest)


    def test_musl_loader_path_file(self):
        """v6 契约：/etc/ld-musl-*.path 必须存在且 owrt-libs 优先。
        根因（2026-12-18 实机）：uhttpd 为 CGI clearenv()，LD_LIBRARY_PATH 不达，
        musl 默认 /lib 优先 → 厂商 libgcc_s（无 __sync_val_compare_and_swap_4）
        抢占 OpenWrt 件 → libjson-c 重定位失败 → ucode 启动即死 → CGI 零输出
        （Bad Gateway）。loader 级 .path 文件不依赖环境变量，clearenv 免疫。"""
        for name in ("etc/ld-musl-mips-sf.path", "etc/ld-musl-mips.path"):
            f = OVERLAY_DIR / name
            self.assertTrue(f.is_file(), f"{name} 缺失")
            content = f.read_text(encoding="utf-8").strip()
            self.assertTrue(content.startswith("/usr/lib/owrt-libs"),
                            f"{name} 必须 owrt-libs 优先: {content!r}")
            self.assertIn("/lib", content)
        # 反向断言：厂商 /lib/libgcc_s.so.1 不可被覆盖（安全边界）
        self.assertFalse((OVERLAY_DIR / "lib/libgcc_s.so.1").exists())


if __name__ == "__main__":
    unittest.main()
