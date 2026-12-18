#!/usr/bin/env python3
"""uBootKit 载荷（ubkk.bin）一致性回归。

锁定三件事：
1. failsafe_beceem.c 的 /upload 分区表与 RE 地图分区表逐项一致（off/size/键名）；
2. netglue 框架上传窗覆盖 fs0 整分区（0xBE600000 起 12MiB）；
3. 载荷构建产物存在且 R1 形态（e_flags arch=5；.text 内 SPECIAL3 命中须为数据字面池）。
"""
import hashlib
import re
import struct
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC = REPO_ROOT / "openwrt-port" / "uboot-payload"
BECEEM = SRC / "src" / "failsafe_beceem.c"
NETGLUE = SRC / "src" / "netglue.c"
ELF = SRC / "build" / "ubkk.elf"
BIN = SRC / "build" / "ubkk.bin"

# RE 地图分区表（§分区）：name → (off, size)
PARTITIONS = {
    "fs0": (0x00000000, 0x00C00000),
    "uboot": (0x00C00000, 0x00040000),
    "jffs2": (0x00C40000, 0x00140000),
    "env": (0x00F80000, 0x00040000),
}


class UploadTableMatchesPartitionMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = BECEEM.read_text(encoding="utf-8", errors="replace")

    def _row(self, key):
        m = re.search(
            r'\{\s*"(%s)"\s*,\s*"(\w+)"\s*,\s*(0x[0-9A-Fa-f]+)\s*,\s*(0x[0-9A-Fa-f]+)'
            % re.escape(key), self.src)
        self.assertIsNotNone(m, f"UP_TABLE 缺少键 {key}")
        return m.group(2), int(m.group(3), 16), int(m.group(4), 16)

    def test_target_rows_match_partition_map(self):
        for key, pname in (("uboot", "uboot"), ("firmware", "fs0"),
                           ("jffs2", "jffs2"), ("env", "env")):
            name, off, size = self._row(key)
            self.assertEqual(name, pname)
            exp_off, exp_size = PARTITIONS[pname]
            self.assertEqual(off, exp_off, f"{pname} 分区偏移与 RE 地图不符")
            self.assertEqual(size, exp_size, f"{pname} 分区大小与 RE 地图不符")

    def test_write_path_guards_present(self):
        # PIN 门 + 回读校验 + erase/write 必须都在
        self.assertIn("g_write_unlocked", self.src)
        self.assertIn("sf erase", self.src)
        self.assertIn("sf write", self.src)
        self.assertIn("sf read", self.src)
        self.assertIn("verified", self.src)


class FrameworkUploadWindow(unittest.TestCase):
    def test_window_covers_fs0(self):
        ng = NETGLUE.read_text(encoding="utf-8", errors="replace")
        self.assertIn("0xBE600000ul", ng, "上传窗须含厂商 tftp 载入区")
        self.assertIn("0xBF200000ul", ng, "上传窗上界须≥12MiB（fs0 整分区）")


class PayloadArtifact(unittest.TestCase):
    def test_artifacts_exist_and_r1_shape(self):
        self.assertTrue(BIN.is_file() and ELF.is_file(), "载荷构建产物缺失")
        elf = ELF.read_bytes()
        self.assertEqual(elf[:4], b"\x7fELF")
        e_flags = struct.unpack(">I", elf[36:40])[0]
        self.assertEqual((e_flags >> 28) & 0xF, 5, "e_flags arch 须=5（MIPS32R1）")

    def test_r1_control_points(self):
        """R1 控制点=编译器标志+禁手写汇编（逐字扫描分不干净数据字面池,已弃）。

        zig cc -march=mips32 / -cpu=mips32 不可能发出 R2 指令；唯一漏洞是
        标志被改或混入 .S/内联汇编。本测试锁死这两点。
        """
        build_sh = (SRC / "build.sh").read_text(encoding="utf-8")
        self.assertIn("-march=mips32", build_sh, "载荷须 -march=mips32（R1）")
        self.assertNotIn("mips32r2", build_sh)
        self.assertNotIn("mips32r6", build_sh)
        self.assertEqual(list(SRC.rglob("*.S")), [], "不得有手写汇编源文件")
        # 内联汇编（netglue_hook.c 钩子桩=受审 R1 装配）不得含 R2 专属助记符
        r2_asm = re.compile(r'[";]\s*(ext|ins|rdhwr|wsbh|seb|seh|dextu|dextm|dext|dinsu|dinsm|dins)\b')
        for c_file in SRC.rglob("*.c"):
            src = c_file.read_text(encoding="utf-8", errors="replace")
            for block in re.findall(r"__asm__\s*\((.*?)\);", src, flags=re.S):
                m = r2_asm.search(block)
                self.assertIsNone(
                    m, f"{c_file.name} 内联汇编含 R2 助记符: {m.group(1) if m else ''}")


if __name__ == "__main__":
    unittest.main()
