"""运行时假定审计测试（2026-12-17 实机故障回归防护）。

实机故障根因复盘：
  1. build_luci_slice.py 用 write_bytes 重建文件丢失执行位 → uhttpd/rpcd/ucode/
     cgi 全部 0644 无法启动 → LuCI 与 uBootKit 打不开；
  2. webwatch 用了厂商 busybox 不存在的 pidof；
  3. 厂商 cms 会整表重载 iptables，一次性防火墙放行会被冲掉；
  4. 厂商 lighttpd.conf 模板无 server.port 行（默认 80），包装器重写必须自校验。

本文件只做纯 python 检查（不解包 squashfs）：切片 tar 权限、脚本命令白名单、
路径存在性（相对 vendor 归档 ∪ 切片 ∪ 本仓库 web/overlay/prebuilt 的并集）、
以及 web 层自身文件权限。
"""
from __future__ import annotations

import re
import tarfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SLICE_TAR = REPO_ROOT / "openwrt-port" / "ci-out" / "rootfs-slice.tar.gz"
VENDOR_TAR = REPO_ROOT / "analysis" / "rootfs" / "U7-rootfs.tar.gz"
OPENWRT_RC = REPO_ROOT / "openwrt-port" / "overlay" / "etc" / "openwrt.rc"
WRAPPER = REPO_ROOT / "openwrt-port" / "web" / "services" / "bin" / "lighttpd"
OVERLAY_DIR = REPO_ROOT / "openwrt-port" / "overlay"
WEB_DIR = REPO_ROOT / "openwrt-port" / "web"
PREBUILT_DIR = REPO_ROOT / "openwrt-port" / "prebuilt"

EXEC_DIRS = ("bin/", "sbin/", "usr/bin/", "usr/sbin/", "usr/libexec/")

# 厂商 busybox 无这些 applet/二进制（2026-12-17 对证 U7-rootfs 归档）——脚本禁用
FORBIDDEN_CMDS = ("pidof", "wget", "nc", "httpd", "flashcp", "sha256sum", "base64")
# 厂商环境确认存在（busybox applet 或独立二进制）
REQUIRED_CMDS = ("killall", "killall5", "iptables", "telnetd", "sed", "grep", "sh", "ash")

# 我方 shell 层引用且必须存在于最终镜像并集中的可执行路径
MUST_EXIST_PATHS = (
    "/usr/sbin/ubusd",
    "/usr/sbin/rpcd",
    "/usr/sbin/uhttpd",
    "/usr/bin/ucode",
    "/usr/bin/uci-bin",
    "/bin/lighttpd.real",
    "/usr/sbin/telnetd",
    "/bin/ash",
    "/bin/busybox",
    "/usr/bin/ubkform",
    "/usr/bin/ubkmtd",
)


def tar_names(tar_path: Path) -> dict[str, tarfile.TarInfo]:
    if not tar_path.is_file():
        return {}
    with tarfile.open(tar_path) as tf:
        return {m.name.lstrip("./"): m for m in tf.getmembers()}


def repo_file_names(root: Path) -> set[str]:
    out: set[str] = set()
    if not root.is_dir():
        return out
    for p in root.rglob("*"):
        if p.is_file() or p.is_symlink():
            out.add(str(p.relative_to(root)))
    return out


def vendor_tools() -> set[str]:
    """vendor 归档中 bin/sbin/usr/bin/usr/sbin 下的文件名（applet 符号链接也算）。"""
    tools: set[str] = set()
    if not VENDOR_TAR.is_file():
        return tools
    with tarfile.open(VENDOR_TAR) as tf:
        for m in tf.getmembers():
            name = m.name.lstrip("./")
            for d in EXEC_DIRS:
                if name.startswith(d) and "/" not in name[len(d):]:
                    tools.add(name[len(d):])
    return tools


class SlicePermissions(unittest.TestCase):
    """切片 tar 内服务端二进制/脚本必须可执行（丢执行位 = 实机故障根因）。"""

    def test_slice_exec_bits(self):
        members = tar_names(SLICE_TAR)
        if not members:
            self.skipTest("rootfs-slice.tar.gz 尚未生成（CI 产物）")
        bad = []
        for name, m in members.items():
            if not m.isfile():
                continue
            if name.startswith(EXEC_DIRS) and not (m.mode & 0o111):
                bad.append(name)
        self.assertEqual(bad, [], f"切片内以下文件丢了执行位: {bad}")

    def test_slice_key_binaries_executable(self):
        members = tar_names(SLICE_TAR)
        if not members:
            self.skipTest("rootfs-slice.tar.gz 尚未生成（CI 产物）")
        for key in ("usr/sbin/uhttpd", "sbin/rpcd", "usr/bin/ucode",
                    "usr/libexec/cgi-io", "www/cgi-bin/luci"):
            if key in members:
                self.assertTrue(members[key].mode & 0o111, f"{key} 不可执行")

    def test_slice_shebang_files_executable(self):
        members = tar_names(SLICE_TAR)
        if not members:
            self.skipTest("rootfs-slice.tar.gz 尚未生成（CI 产物）")
        bad = []
        with tarfile.open(SLICE_TAR) as tf:
            for m in tf.getmembers():
                if not m.isfile() or (m.mode & 0o111):
                    continue
                f = tf.extractfile(m)
                if f and f.read(2) == b"#!":
                    bad.append(m.name)
        self.assertEqual(bad, [], f"shebang 脚本丢了执行位: {bad}")


class CommandAudit(unittest.TestCase):
    """shell 层命令白名单：禁用厂商没有的命令；要求依赖命令存在。"""

    @classmethod
    def setUpClass(cls):
        cls.scripts = []
        for p in (OPENWRT_RC, WRAPPER):
            if p.is_file():
                cls.scripts.append(p)
        for root in (OVERLAY_DIR, WEB_DIR):
            if root.is_dir():
                for p in root.rglob("*"):
                    if p.is_file() and p.suffix in (".sh", "") and p.stat().st_size < 200000:
                        try:
                            if p.read_bytes()[:2] == b"#!":
                                cls.scripts.append(p)
                        except OSError:
                            pass

    def test_no_forbidden_commands(self):
        bad = []
        for p in self.scripts:
            text = p.read_text(encoding="utf-8", errors="replace")
            for cmd in FORBIDDEN_CMDS:
                if re.search(r"\b%s\b" % re.escape(cmd), text):
                    bad.append(f"{p.relative_to(REPO_ROOT)}: {cmd}")
        self.assertEqual(bad, [], f"shell 层引用了厂商不存在的命令: {bad}")

    def test_required_commands_available(self):
        tools = vendor_tools()
        if not tools:
            self.skipTest("vendor 归档不可用")
        missing = [c for c in REQUIRED_CMDS if c not in tools]
        self.assertEqual(missing, [], f"脚本依赖的命令在厂商 rootfs 不存在: {missing}")


class PathAudit(unittest.TestCase):
    # assemble_image.py 的安装映射（prebuilt 相对路径 → 镜像路径）
    PREBUILT_MAP = {
        "bin/jshn": "usr/bin/jshn",
        "bin/ubus": "usr/bin/ubus",
        "bin/uci": "usr/bin/uci-bin",
        "sbin/ubusd": "usr/sbin/ubusd",
        "bin/ubkform": "usr/bin/ubkform",
        "bin/ubkmtd": "usr/bin/ubkmtd",
    }

    def test_must_exist_paths(self):
        names: set[str] = set()
        names |= repo_file_names(OVERLAY_DIR)
        names |= repo_file_names(WEB_DIR)
        slice_names = set(tar_names(SLICE_TAR))
        with tarfile.open(VENDOR_TAR) as tf:
            vendor = {m.name.lstrip("./") for m in tf.getmembers()}
        universe = vendor | slice_names | names
        # prebuilt 按 assemble_image.py 映射并入
        for src, dst in self.PREBUILT_MAP.items():
            if (PREBUILT_DIR / src).is_file():
                universe.add(dst)
        # 厂商 lighttpd 保留为 lighttpd.real
        if "bin/lighttpd" in vendor:
            universe.add("bin/lighttpd.real")
        missing = []
        for p in MUST_EXIST_PATHS:
            rel = p.lstrip("/")
            alts = [rel]
            if rel.startswith("usr/sbin/"):
                alts.append("sbin/" + rel[len("usr/sbin/"):])
            if not any(a in universe for a in alts):
                missing.append(p)
        self.assertEqual(missing, [], f"引用路径在镜像并集里不存在: {missing}")


class WebLayerPermissions(unittest.TestCase):
    """安装行为审计：install_web_layer 产出的 CGI/脚本必须可执行。

    （web 层源文件在 git 中不必带执行位——执行位由安装代码显式赋予，
    这里直接跑安装代码验证最终形态，覆盖 2026-12-17 故障的同一失效面。）
    """

    def test_install_web_layer_sets_exec_bits(self):
        import importlib.util
        import shutil
        import sys
        import tempfile

        assemble = REPO_ROOT / "openwrt-port" / "build" / "assemble_image.py"
        ui = REPO_ROOT / "openwrt-port" / "vendor" / "ubootkit-ui"
        if not ui.is_dir():
            self.skipTest("vendor/ubootkit-ui 缺失")
        spec = importlib.util.spec_from_file_location("assemble_image_mod", assemble)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["assemble_image_mod"] = mod
        spec.loader.exec_module(mod)
        real_chown = mod.os.chown
        mod.os.chown = lambda *a, **k: None  # 测试环境非 root
        tmp = Path(tempfile.mkdtemp(prefix="rt-audit-"))
        try:
            rootfs = tmp / "rootfs"
            (rootfs / "bin").mkdir(parents=True)
            # 伪厂商 lighttpd（安装逻辑要求存在；wrapper 继承其模式 → 必须 0755）
            fake = rootfs / "bin" / "lighttpd"
            fake.write_bytes(b"\x7fELF fake")
            fake.chmod(0o755)
            os = mod.os
            extra: dict = {}
            mod.install_web_layer(rootfs, REPO_ROOT / "openwrt-port" / "web", extra)
            bad = []
            for p in rootfs.rglob("*"):
                if not p.is_file():
                    continue
                rel = str(p.relative_to(rootfs))
                head = p.read_bytes()[:2]
                need_x = rel.startswith("www/cgi-bin/ubk/") or \
                    rel.startswith("etc/init.d/") or \
                    rel.startswith("etc/uci-defaults/") or \
                    rel == "bin/lighttpd" or rel == "bin/lighttpd.real"
                if need_x and not (p.stat().st_mode & 0o111):
                    bad.append(rel)
                if head == b"#!" and rel.startswith(("www/cgi-bin/", "etc/init.d/", "etc/uci-defaults/")) \
                        and not (p.stat().st_mode & 0o111):
                    bad.append(rel + " (shebang)")
            self.assertEqual(bad, [], f"安装后不可执行: {bad}")
            # wrapper 内容与端口重写约定
            wrap = (rootfs / "bin" / "lighttpd").read_text(encoding="utf-8")
            self.assertIn("server.port = 8080", wrap)
            # 2026-12-18 用户决定：/ubootkit/ 站点与其 CGI 端点为误添加，不进镜像
            self.assertFalse((rootfs / "www" / "cgi-bin" / "ubk").exists(),
                             "ubootkit CGI 端点不得再安装")
            self.assertFalse((rootfs / "www" / "ubootkit").exists(),
                             "ubootkit 独立站点不得再安装")
            self.assertFalse((rootfs / "usr" / "share" / "ubootkit").exists(),
                             "ubootkit 共享库不得再安装")
        finally:
            mod.os.chown = real_chown
            shutil.rmtree(tmp, ignore_errors=True)


class UhttpdStartup(unittest.TestCase):
    """uhttpd 监听参数回归防护（2026-12-17：缺 -p 报 No sockets bound 后退出）。"""

    def test_uhttpd_listen_arg_present(self):
        text = OPENWRT_RC.read_text(encoding="utf-8")
        self.assertIn("$uhttpd_bin", text, "openwrt.rc 应启动 uhttpd")
        self.assertGreaterEqual(text.count("-p 0.0.0.0:80"), 2,
                                "uhttpd 初启与 webwatch 重启都必须带 -p 监听参数")


class WrapperHardening(unittest.TestCase):
    def test_wrapper_verifies_port_rewrite(self):
        text = WRAPPER.read_text(encoding="utf-8")
        self.assertIn("server.port = 8080", text)
        self.assertIn("fallback", text, "包装器应带端口重写自校验与兜底")

    def test_webwatch_uses_killall(self):
        text = OPENWRT_RC.read_text(encoding="utf-8")
        self.assertIn("killall -0", text)
        self.assertNotIn("pidof", text)

    def test_firewall_replay_present(self):
        text = OPENWRT_RC.read_text(encoding="utf-8")
        self.assertIn("fw_rules", text)
        self.assertIn("for port in 80 8080 23", text)
        self.assertIn("iptables -I INPUT", text)


class UciStoreUnify(unittest.TestCase):
    """uci 存储合一回归防护（2026-18-18 实测：LuCI themes/null 根因=config 存储分裂）。
    LuCI 的 ucode uci 模块经 libuci 直读 /etc/config；usr/bin/uci 包装器写 jffs2
    存储。必须：①镜像种子 /etc/config/luci 带 mediaurlbase（未挂载 jffs2 也可渲染主题）；
    ②openwrt.rc 播种后 bind-mount 存储覆盖 /etc/config（读写侧合一）。"""

    def test_luci_config_seeded(self):
        p = OVERLAY_DIR / "etc" / "config" / "luci"
        self.assertTrue(p.is_file(), "overlay/etc/config/luci 种子必须存在")
        text = p.read_text(encoding="utf-8")
        self.assertIn("mediaurlbase '/luci-static/bootstrap'", text)
        self.assertIn("resourcebase '/luci-static/resources'", text)
        self.assertIn("option lang ", text)

    def test_openwrt_rc_binds_store(self):
        text = OPENWRT_RC.read_text(encoding="utf-8")
        self.assertIn("/mnt/jffs2/openwrt/config", text)
        self.assertIn('grep -q " /mnt/jffs2 " /proc/mounts', text,
                      "须先验 /mnt/jffs2 真实挂载（防 mkdir 落入 initramfs 影子目录）")
        self.assertIn("[ ! -e \"$store/$b\" ] && cp", text,
                      "播种须逐文件守卫（BusyBox 1.14.3 cp 无 -n，禁用 cp -n）")
        self.assertIn("[ ! -f \"$store/luci\" ]", text,
                      "store 内 luci 未就位不得 bind（空库=毁种子视图）")
        self.assertIn('mount -o bind "$store" /etc/config', text,
                      "启动须 bind-mount 存储覆盖 /etc/config 统一读写侧")

    def test_no_cp_n_option(self):
        """回归：cp -n 在 BusyBox 1.14.3 报 invalid option 并空操作——v7.2 实机根因。"""
        text = OPENWRT_RC.read_text(encoding="utf-8")
        self.assertNotIn("cp -n", text,
                         "BusyBox 1.14.3 cp 不支持 -n（v7.2 themes/null 实机根因）")


if __name__ == "__main__":
    unittest.main()
