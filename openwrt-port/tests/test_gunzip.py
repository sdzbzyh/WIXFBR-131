#!/usr/bin/env python3
# compat_gunzip.c 主机侧往返测试：gzip 压缩→gunzip 解压→逐字节比对。
# 覆盖：高熵(动态哈夫曼)/长匹配/混合(-1 级)。无 cc 时跳过。
import os, shutil, subprocess, sys, tempfile, unittest, gzip as gz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "uboot-payload", "src", "compat", "compat_gunzip.c")

HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned long ulong;
int gunzip(void *dst, int dstlen, unsigned char *src, unsigned long *lenp);
int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb");
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    unsigned char *in = malloc(sz); if(fread(in,1,sz,f)!=(size_t)sz) return 2; fclose(f);
    f = fopen(argv[2], "rb");
    fseek(f, 0, SEEK_END); long want = ftell(f); fseek(f, 0, SEEK_SET);
    unsigned char *exp = malloc(want); if(fread(exp,1,want,f)!=(size_t)want) return 2; fclose(f);
    unsigned char *out = malloc(want + 64);
    unsigned long got = sz;
    int r = gunzip(out, (int)want + 64, in, &got);
    int ok = (r == 0 && got == (unsigned long)want && memcmp(out, exp, want) == 0);
    printf("rc=%d got=%lu want=%ld match=%d\n", r, got, want, ok);
    return !ok;
}
'''

class TestGunzip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        if not cc or not os.path.exists(SRC):
            raise unittest.SkipTest("no cc or no compat_gunzip.c")
        cls.tmp = tempfile.mkdtemp(prefix="gztest")
        # 剥掉 u-boot 头依赖
        data = open(SRC, encoding="utf-8").read().replace("#include <common.h>", "")
        open(os.path.join(cls.tmp, "compat_gunzip.c"), "w", encoding="utf-8").write(data)
        open(os.path.join(cls.tmp, "test.c"), "w", encoding="utf-8").write(HARNESS)
        cls.exe = os.path.join(cls.tmp, "t")
        subprocess.check_call([cc, "-O2", "-w", "-Wno-implicit-function-declaration", "-o", cls.exe,
                               os.path.join(cls.tmp, "test.c"),
                               os.path.join(cls.tmp, "compat_gunzip.c")])

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "tmp"):
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def _roundtrip(self, raw, level):
        with open(os.path.join(self.tmp, "in.bin"), "wb") as f:
            f.write(raw)
        with open(os.path.join(self.tmp, "in.gz"), "wb") as f:
            f.write(gz.compress(raw, level))
        out = subprocess.run([self.exe, os.path.join(self.tmp, "in.gz"),
                              os.path.join(self.tmp, "in.bin")],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("match=1", out.stdout)

    def test_high_entropy(self):
        self._roundtrip(os.urandom(100000), 9)

    def test_long_matches(self):
        self._roundtrip(b"A" * 50000, 9)

    def test_mixed_level1(self):
        self._roundtrip((b"0123456789abcdef" * 4000 + bytes(range(256))) * 2, 1)

    def test_tiny(self):
        self._roundtrip(b"x", 9)

if __name__ == "__main__":
    unittest.main()
