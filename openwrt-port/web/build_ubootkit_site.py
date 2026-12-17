#!/usr/bin/env python3
"""构建 uBootKit 维护站静态资源（WIXFBR-131 移植版）。

上游 UI（openwrt-port/vendor/ubootkit-ui/）冻结不改；本脚本拷贝到输出目录并做
URL 适配，使站点挂在 uhttpd 的 /ubootkit/ 下、API 走 /cgi-bin/ubk/：

  1. HTML 内 src/href 的 /style.css、/main.js、/apply.js 等 → 相对路径；
  2. JS 内页面链接 '/xxx.html' → '/ubootkit/xxx.html'（含 pathMap 页面表）；
  3. JS/HTML 内 API 字面量 '/<api>' → '/cgi-bin/ubk/<api>'；
  4. '/cgi-bin/luci' 链接保持不变（进 LuCI 的入口）。

输出：  <out>/ubootkit/  （页面） + 返回待安装 API 脚本源目录
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

PAGES = [
    "index.html", "settings.html", "backup.html", "env.html", "mac.html",
    "network.html", "reboot.html", "syslog.html", "webterm.html",
    "firmware.html", "uboot.html", "boot.html", "initramfs.html",
    "ptable.html", "cdt.html", "404.html",
]
ASSET_JS = ["main.js", "apply.js", "bootmgr.js", "mac-eeprom.js", "restore.js"]

# API 端点字面量（main.js/apply.js/… 中出现的根路径 API）→ /cgi-bin/ubk/
API_PATHS = [
    "/sysinfo", "/version", "/reboot",
    "/env/list", "/env/set", "/env/unset", "/env/reset/single",
    "/env/reset/all", "/env/restore",
    "/mac/info", "/mac/set",
    "/network/info", "/network/set", "/network/reset",
    "/syslog/poll",
    "/webterm/cmdlist", "/webterm/exec", "/webterm/upload",
    "/upload", "/result",
    "/mmc/plan", "/mmc/apply", "/uboot/plan", "/uboot/apply",
    "/boot/plan", "/boot/apply",
    "/repart/plan", "/repart/apply", "/mibib/reload",
    "/api/storage", "/api/systems", "/restore/plan", "/backup",
]
ASSET_REFS = ["/style.css", "/main.js", "/apply.js", "/bootmgr.js",
              "/mac-eeprom.js", "/restore.js"]


def rewrite_html(text: str) -> str:
    for a in ASSET_REFS:
        text = text.replace('href="%s"' % a, 'href="%s"' % a.lstrip("/"))
        text = text.replace("href='%s'" % a, "href='%s'" % a.lstrip("/"))
        text = text.replace('src="%s"' % a, 'src="%s"' % a.lstrip("/"))
        text = text.replace("src='%s'" % a, "src='%s'" % a.lstrip("/"))
    text = rewrite_literals(text)
    return text


def rewrite_literals(text: str) -> str:
    # 先做页面链接（长键优先），再做 API
    for p in PAGES:
        for q in ("'", '"'):
            text = text.replace("%s/%s%s" % (q, p, q), "%s/ubootkit/%s%s" % (q, p, q))
    # pathMap 的根键 "'/': 'sysinfo'" → "'/ubootkit/': 'sysinfo'"
    text = text.replace("'/': 'sysinfo'", "'/ubootkit/': 'sysinfo'")
    text = text.replace('"/": \'sysinfo\'', '"/ubootkit/": \'sysinfo\'')
    for a in API_PATHS:
        for q in ("'", '"'):
            text = text.replace("%s%s%s" % (q, a, q), "%s/cgi-bin/ubk%s%s" % (q, a, q))
    return text


def build(src: Path, out: Path) -> None:
    site = out / "ubootkit"
    if site.exists():
        shutil.rmtree(site)
    site.mkdir(parents=True)
    missing = []
    for f in PAGES:
        s = src / f
        if not s.exists():
            missing.append(f)
            continue
        (site / f).write_text(rewrite_html(s.read_text(encoding="utf-8")),
                              encoding="utf-8", newline="\n")
    for f in ASSET_JS + ["style.css"]:
        s = src / f
        if not s.exists():
            missing.append(f)
            continue
        if f == "style.css":
            (site / f).write_bytes(s.read_bytes())
        else:
            (site / f).write_text(rewrite_literals(s.read_text(encoding="utf-8")),
                                  encoding="utf-8", newline="\n")
    if missing:
        print("build_ubootkit_site: 缺少上游文件: %s" % ", ".join(missing),
              file=sys.stderr)
        sys.exit(1)
    # 站点首页：无 index.html 时生成（index.html 上游有 → 已拷贝改写）
    # 版本标记，便于测试核对
    (site / ".ubootkit-site").write_text("wixfbr131-v2\n", encoding="utf-8")
    print("build_ubootkit_site: %d 页 + %d 资源 → %s" %
          (len(PAGES), len(ASSET_JS) + 1, site))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="openwrt-port/vendor/ubootkit-ui")
    ap.add_argument("--out", default="openwrt-port/build/out")
    args = ap.parse_args()
    build(Path(args.src), Path(args.out))


if __name__ == "__main__":
    main()
