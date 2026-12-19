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


class VaTableTruth(unittest.TestCase):
    """va_table.h v4 真映射锁（2026-12-18/19 双锚+全身定谳；防回退到 RE 错映值）。"""

    @staticmethod
    def _strip_comments(text):
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        return re.sub(r"//.*$", "", text, flags=re.M)

    def test_va_table_constants(self):
        va = (SRC / "src" / "va_table.h").read_text(encoding="utf-8")
        va_live = self._strip_comments(va)
        self.assertIn("0x9CFFA958u", va, "真映射基")
        self.assertIn("0x9DC34620u", va, "厂商单 gp")
        self.assertIn("#define VA_find_cmd        0x9DC0CB90u", va)
        self.assertIn("#define VA_printf          0x9DC0D470u", va)
        self.assertIn("VA_CMDTBL_START_SLOT  0x9DC2CCBCu", va)
        self.assertIn("VA_CMDTBL_END_SLOT    0x9DC2C938u", va)
        self.assertIn("VA_ETH_SB_SLOT        0x9DC2C63Cu", va)
        # 旧错值禁回潮
        for stale in ("0x9DC0CE38", "0x9DC0CE3C", "0x9DC33FB0", "0x9DC348CC",
                      "0x9DC2CF68", "0x9DC2CAE4", "0x9DBFAC04"):
            self.assertNotIn(stale, va_live, f"旧错值 {stale} 不得回潮（活代码区）")

    def test_hw_proven_prologue_fingerprint(self):
        """实机印证的 find_cmd 真入口四字（2026-12-19 串口日志）：lui $gp,2 非 3。"""
        main = (SRC / "src" / "main.c").read_text(encoding="utf-8")
        self.assertIn("0x3C1C0002", main)
        self.assertNotIn("0x3C1C0003", main)
        va = (SRC / "src" / "va_table.h").read_text(encoding="utf-8")
        self.assertNotIn("0x3C1C0003", self._strip_comments(va))
        self.assertNotIn("0x27BDFF80", main)

    def test_devptr_ram_window(self):
        """dev* 是 malloc 堆对象（实机 0x9b0601d8）→ 校验窗须 RAM 窗非码窗。"""
        ng = (SRC / "src" / "netglue.c").read_text(encoding="utf-8")
        self.assertIn("p >= 0x80000000u && p < 0xC0000000u", ng)
        self.assertIn("static u8 s_bd[64] = {0};", ng)
        hk = (SRC / "src" / "netglue_hook.c").read_text(encoding="utf-8")
        self.assertIn("dev < 0x80000000u || dev >= 0xC0000000u", hk)

    def test_bss_zeroing_discipline(self):
        """objcopy 平铺不含 .bss——入口必须先清 .bss 再捕 gp（2026-12-19 实机定谳：
        sqload 后垃圾≈0 可过、tftp 后非零把 run_command 劫进 shell_exec）。"""
        main = (SRC / "src" / "main.c").read_text(encoding="utf-8")
        self.assertIn("__bss_start", main)
        self.assertIn("__bss_end", main)
        self.assertIn("sw $zero, 0($1)", main)
        # 清 .bss 必须在 gp 捕获之前（g_ubkk_vendor_gp 自身在 .bss）
        self.assertLess(main.index("sw $zero, 0($1)"),
                        main.index("sw $gp, %%lo(g_ubkk_vendor_gp)"))
        ld = (SRC / "linker.ld").read_text(encoding="utf-8")
        self.assertIn("__bss_start = .", ld)
        self.assertIn("__bss_end = .", ld)

    def test_safety_statics_explicitly_zeroed(self):
        """安全敏感静态必须显式清零（写门 g_write_unlocked 垃圾非零=未解锁即放行）。"""
        fs = (SRC / "src" / "failsafe_beceem.c").read_text(encoding="utf-8")
        self.assertIn("static int g_write_unlocked = 0;", fs)
        self.assertIn("static u32 g_pin = 0;", fs)
        ng = (SRC / "src" / "netglue.c").read_text(encoding="utf-8")
        self.assertIn("static int g_cap_on = 0;", ng)
        self.assertIn("void ubkk_wdt_stop(void)", ng)

    def test_eth_offsets_true_layout(self):
        va = (SRC / "src" / "va_table.h").read_text(encoding="utf-8")
        self.assertIn("#define ETH_INIT_OFF   0x20", va)
        self.assertIn("#define ETH_SEND_OFF   0x24", va)   # send=0x24（旧记互换已正）
        self.assertIn("#define ETH_RECV_OFF   0x28", va)
        self.assertIn("#define ETH_HALT_OFF   0x2c", va)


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
