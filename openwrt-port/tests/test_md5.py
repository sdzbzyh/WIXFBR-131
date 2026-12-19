#!/usr/bin/env python3
# shell_wl.c 内 MD5 主机侧已知向量测试（RFC1321）。无 cc 时跳过。
import os, re, shutil, subprocess, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "uboot-payload", "src", "shell_wl.c")

HARNESS_HEAD = r'''
#include <stdio.h>
#include <string.h>
typedef unsigned int u32;
'''
HARNESS_MAIN = r'''
int main(void) {
    unsigned char out[16]; int i;
    const char *v[4] = {"abc", "", "The quick brown fox jumps over the lazy dog", "x"};
    int l[4] = {3, 0, 43, 1};
    const char *want[4] = {"900150983cd24fb0d6963f7d28e17f72",
                           "d41d8cd98f00b204e9800998ecf8427e",
                           "9e107d9d372bb6826bd81d3542a419d6",
                           "9dd4e461268c8034f5c8564e155c67a6"};
    int allok = 1;
    for (int k = 0; k < 4; k++) {
        md5((const unsigned char*)v[k], l[k], out);
        char hex[33];
        for (i = 0; i < 16; i++) sprintf(hex+2*i, "%02x", out[i]);
        int ok = strcmp(hex, want[k]) == 0;
        allok &= ok;
        printf("%s match=%d\n", hex, ok);
    }
    return !allok;
}
'''

class TestMd5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        if not cc or not os.path.exists(SRC):
            raise unittest.SkipTest("no cc or no shell_wl.c")
        src = open(SRC, encoding="utf-8").read()
        i = src.index("/* MD5（RFC1321 标准实现")
        body = src[i:].replace("#include <common.h>", "")
        cls.tmp = tempfile.mkdtemp(prefix="md5t")
        open(os.path.join(cls.tmp, "t.c"), "w", encoding="utf-8").write(
            HARNESS_HEAD + body + HARNESS_MAIN)
        cls.exe = os.path.join(cls.tmp, "t")
        subprocess.check_call([cc, "-O2", "-w", "-Wno-implicit-function-declaration", "-o", cls.exe,
                               os.path.join(cls.tmp, "t.c")])

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "tmp"):
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_rfc_vectors(self):
        out = subprocess.run([self.exe], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(out.stdout.count("match=1"), 4, out.stdout)

if __name__ == "__main__":
    unittest.main()
