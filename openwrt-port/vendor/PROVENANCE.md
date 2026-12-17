# vendor/ 目录资产来源说明（中文）

本目录存放从上游仓库**只读引用**的第三方资产，供移植工作对照与复用。上游内容未做修改性提交（仅本地移植适配时另行拷贝改写）。

## ubootkit-ui/

- 来源：`https://github.com/sdzbzyh/uboot-qsdk12.5-build`，分支 `arena/8dd2788f-uboot-qsdk12-5-build`，路径 `assets/pa220-fsdata/`（该分支为 UI 最全版本，含 firmware/uboot/boot/initramfs 页与 apply.js/bootmgr.js/mac-eeprom.js/restore.js）。
- 内容：uBootKit（Argon 风格）Web UI 静态资源：index/settings/backup/env/mac/network/reboot/syslog/webterm/firmware/uboot/boot/initramfs/404 页面 + main.js（含内置中英文 i18n）+ style.css（深色优先、蓝色强调、侧边导航、明暗主题）。
- 用途：移植为本设备 `/www/ubootkit/` 维护站（API 后端改由 Linux 侧 CGI 实现，见 `../docs/uBootKit-移植方案.md`）。

## ubootkit-docs/

- 来源：同上仓库，分支 `feature/pa220-ubootkit-web`：
  - `doc/pa220/WEB-UI-DESIGN.md`（UI 设计目标/视觉规范——移植风格的权威依据）
  - `doc/pa220/FEATURE-MATRIX.md`（uBootKit→PA-220 功能适配矩阵——移植映射的权威依据）
  - `doc/PA220-MAINTENANCE.md`（维护功能盘点：网络服务/镜像校验/存储/环境变量等能力清单）
  - `patches/pa220/0001-pa220-read-only-maintenance-command.patch`（只读维护命令设计参考）

## luci-tpl/

- 来源：同上仓库，分支 `arena/8dd2788f-uboot-qsdk12-5-build`，路径 `openwrt/` 下：
  - `menu-sensors.json` / `menu-tz` 类 LuCI menu.d 模板（自定义 LuCI 菜单的写法范例）
  - `acl-sensors.json`（rpcd ACL 范例）
  - `view-boot.js`（现代 LuCI JS view 范例）
  - `91-pa220-luci-zh`（LuCI 简体中文默认语言 uci-defaults 范例）
  - `po2lmo.py` / `pa220.zh-cn.po`（.po → .lmo 简体中文翻译管线范例）
  - `openwrt-README.md`（其 OpenWrt 集成构建说明，方法参考）
- 用途：照此模式为 WIXFBR-131 编写 `openwrt-port/luci/` 下的菜单、ACL、视图与中文 i18n。

## 上游审阅范围（记录）

已审阅 `sdzbzyh/uboot-qsdk12.5-build` 全部分支树：`main`、`fix/fg2000-aw9523-led`、`feature/pa220-independent-build`、`feature/pa220-octeon`、`feature/pa220-maintenance`、`feature/pa220-ubootkit-web`、`arena/8dd2788f-…`、`arena/c9552be4-…`、`arena/fceca22a-…`（各约 3.9 万文件，含完整 u-boot-2016 源树与 staging_dir）。
