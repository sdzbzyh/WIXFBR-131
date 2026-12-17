# WIXFBR-131 OpenWrt 移植（v2：简体中文 LuCI + uBootKit 维护站 + 厂厂 Web 共存）

> 本文档以中文撰写。设计细节见 [`docs/uBootKit-移植方案.md`](docs/uBootKit-移植方案.md)；
> 交付状态见 [`docs/port-status.md`](docs/port-status.md)。
> **候选镜像，仅限用户自行用编程器/按既定流程刷写；本项目从未向任何硬件写入。**

## 一、这是什么

把 OpenWrt 用户态与 Web 管理层叠加到 WIXFBR-131（BCS5350 + RT3050F）的
**经验证可启动的 U7 厂商固件**上：

| 组成 | 说明 |
|---|---|
| 内核/驱动/厂商守护进程 | 原样保留（U7 2.6.29.4 内核、iNIC/bcmlan/veosm、NP/WP 双核契约） |
| **简体中文 LuCI（主 Web，:80）** | 由 GitHub Actions 构建的 OpenWrt 25.12 LuCI 栈（uhttpd + rpcd + ucode + luci + luci-i18n-base-zh-cn） |
| **uBootKit 维护站（/ubootkit/）** | 移植自 `sdzbzyh/uboot-qsdk12.5-build` 的 Argon 风格维护界面（系统信息/环境变量/MAC/网络/备份/固件/启动管理/日志/Web 终端），后端为 Linux 侧 CGI |
| **厂商 Web（:8080）** | 原厂 lighttpd 界面零改动，仅由 `/bin/lighttpd` 包装器改注入端口（`msg_center` 启动命令不动） |
| OpenWrt 服务层 | `ubusd`/`rpcd`/`uhttpd` + `/etc/openwrt.rc`（busybox init 环境，非 procd） |

## 二、镜像契约（编程器写入文件）

`artifacts/openwrt-u7/U7-openwrt.bin`：**16 MiB 全片镜像**，布局与 U7.bin 一致：

| 偏移 | 内容 | 说明 |
|---|---|---|
| `0x00000000 – bytes_used` | 新 SquashFS（4:0，LZMA1，块 131072，无碎片） | 含厂商全部文件 + OpenWrt 层 + Web 层 + LuCI 切片 |
| `bytes_used – 0x00C00000` | 0xFF 空白 | 已验证 U7.bin 同区段全 0xFF（安全余量区） |
| `0x00C00000 – 0x01000000` | **逐字节保留 U7.bin** | uboot/jffs2/env/dsd/cs/fs1 等分区（含设备唯一配置） |

运行时升级另有 **`U7-openwrt-rootfs.bin`**（纯 SquashFS，供 uBootKit「固件」页上传
写入 `fs0` 分区；**整片文件请勿上传到运行时升级**，CGI 会拒绝大于 12 MiB 的镜像）。

合成器 `build/assemble_image.py` 硬校验：SquashFS 参数、逐文件内容/元数据、
ELF（MIPS32R2 o32 静态）、`/etc/inittab` 精确补丁、`/bin/lighttpd` 包装替换、
`0x00C00000` 之后逐字节不变、镜像哈希入清单（`image-manifest.txt`）。

## 三、Web 入口

| 入口 | 地址 | 说明 |
|---|---|---|
| LuCI（主） | `http://192.168.15.1/` | 简体中文（`系统→系统→语言`可切换），菜单含：设备信息、uBootKit 维护站、厂商 Web |
| uBootKit 维护站 | `http://192.168.15.1/ubootkit/` | 保持原 Argon 风格（深色/浅色、侧边导航、卡片、移动端适配），功能入口与原版一致 |
| 厂商 Web | `http://192.168.15.1:8080/` | 原厂界面（lighttpd），零改动 |

uBootKit 的写入类功能受 **uci 安全开关**（默认全关，LuCI「设备信息」页可切换）：

| 开关 | 作用 | 默认 |
|---|---|---|
| `ubootkit.main.write` | 固件刷写/备份恢复/网络修改/终端上传（plan→token→apply→读回校验） | 0 |
| `ubootkit.main.env_write` | U-Boot 环境变量编辑/启动槽切换 | 0 |
| `ubootkit.main.webterm_shell` | Web 终端放开完整 shell（默认仅白名单命令） | 0 |

锁定项（入口保留并说明原因）：Bootloader 更新（BCS5350 U-Boot 无重建产物/无救砖链）、
MAC 写入（安全契约禁止 setmac）、全环境复位（无出厂环境快照）、MIBIB/重分区（平台不适用）。

## 四、目录结构

```
openwrt-port/
├── README.md               本文
├── docs/                   设计与状态文档（中文）
├── vendor/                 上游 uBootKit 资产（只读引用，附来源说明 PROVENANCE.md）
├── recon/                  uBootKit 九分支文件清单存档（gzip）
├── web/                    Web 层源
│   ├── ubootkit/api/       CGI 端点（busybox sh，33 个）+ lib/common.sh
│   ├── ubkform.c/ubkmtd.c  设备端助手（multipart 解析 / MTD 擦写读回）
│   ├── build_ubootkit_site.py  站点构建（URL 适配，上游 UI 不改）
│   ├── luci/files/         LuCI 菜单/视图/中文默认/ubootkit 配置
│   └── services/           openwrt.rc、init.d 脚本、lighttpd 包装器
├── overlay/                根文件系统叠加层（含 /etc/openwrt.rc v2、uci 包装器）
├── prebuilt/               自研静态组件二进制（zig MIPS32R2 BE，入仓保证 CI 一致）
├── build/                  构建脚本（fetch_sources/build_host_tools/build_components/
│                           build_luci_slice/assemble_image）
├── target/linux/wixfbr131/ OpenWrt 目标定义（工具链参考）
├── ci-out/                 CI 产物（rootfs-slice.tar.gz、构建日志）——CI 自动提交
└── tests/                  离线测试（26 项，纯 Python）
```

## 五、构建

### 5.1 GitHub Actions（主路径）

推送即触发（`.github/workflows/openwrt-luci-build.yml`）：

1. 拉取固定源码构建 xz 5.4.1 + squashfs-tools 4.7.5（与本地逐字节一致配方）；
2. zig 静态构建 ubkform/ubkmtd（prebuilt 的 jshn/ubus/uci/ubusd 直接入库复用）；
3. 下载 OpenWrt 发布版 ImageBuilder（mips_24kc BE，与设备 MIPS32R2 O32 兼容），
   构建含 `luci + luci-i18n-base-zh-cn` 的 rootfs；
4. `build_luci_slice.py` 提取 LuCI 栈切片 → `openwrt-port/ci-out/rootfs-slice.tar.gz`；
5. `assemble_image.py --web-slice …` 合成 `U7-openwrt.bin` + `U7-openwrt-rootfs.bin`；
6. 跑 26 项离线测试，**全部产物 git commit 回仓库**（`[skip ci]` 防回环）+ Actions artifact 双备份。

### 5.2 本地（无 LuCI 切片的中间镜像）

```sh
# 依赖：python3、gcc/make/cmake、（推荐）已构建的 host 工具
sh openwrt-port/build/fetch_sources.sh   /home/user/build
sh openwrt-port/build/build_host_tools.sh /home/user/build
sh openwrt-port/build/build_components.sh /home/user/build   # zig 构建 jshn/ubus/uci/ubusd
sudo env WIXFBR_BUILD_DIR=/home/user/build python3 openwrt-port/build/assemble_image.py
python3 -m unittest discover -s openwrt-port/tests
```

不带 `--web-slice` 时镜像含 Web 层但无 LuCI 静态资源（uBootKit 站与 CGI 可用，
LuCI 菜单/视图就位但 luci-base 前端需 CI 切片）。

## 六、启动契约（不得破坏）

`inittab`：`::sysinit:/setup_np.msh` → `::sysinit:/etc/openwrt.rc` → `ttyS0::respawn:-/bin/ash`。

1. `/setup_np.msh`（厂商）：挂 jffs2、加载全部驱动（含 mid==WIXFBR-131 时跳过
   si3217x）、cert_gen、msg_center（其内部 `killall lighttpd; lighttpd -f
   /mnt/jffs2/conf/app/lighttpd.conf &` 被包装器改写到 :8080）、`check_WP_NFS` 保持原样；
2. `/etc/openwrt.rc`（本项目）：目录/日志 → uci 持久存储种子（`/mnt/jffs2/openwrt/config`）
   → uci-defaults（含 LuCI 简体中文）→ 网络持久配置 → ubusd/rpcd/uhttpd → webwatch 守护。

持久写入仅限 `/mnt/jffs2/openwrt/`（uci 存储，`/usr/bin/uci` 包装器路由）；
`/etc` 只读；安全禁区（`adjust_power`、`wifi_eeprom save`、`setmac`、`wifi_default.sh`、
`SaveExtE2P`、`fwupgrade`、`fw_setenv/saveenv` 自动化、任何 MTD/U-Boot 自动写入）依旧有效，
离线测试对其做注释感知的回归检查。

## 七、验证状态

- 离线：26 项测试全过（镜像结构/清单一致/叠加层安全/Web 层源级回归/站点 URL 适配）。
- CI：见 Actions 运行记录（openwrt-luci-build）；产物随每次运行回仓。
- **实机验证未进行**（用户自行刷写并验收）：LuCI 登录、三 Web 入口、厂商功能
  （WiMAX/WiFi/LED/WPS/telnetd/udhcpd）、uBootKit 各页、固件升级闭环。
