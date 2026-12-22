'use strict';
'require view';
'require ui';

// uBootKit —— bootloader 维护说明页（LuCI 原生视图）。
// 2026-12-18 用户决定：/ubootkit/ 独立站点与其 CGI 端点为误添加，整套移除；
// bootloader（U-Boot）的更改 / 备份 / 还原改由 uBootKit U-Boot 侧
// failsafe Web 承担。本页只做入口指引与安全须知，不触碰任何 flash 写路径。

return view.extend({
	render: function () {
		return E('div', {'class': 'cbi-map'}, [
			E('h2', {}, _('uBootKit · bootloader 维护（U-Boot 侧）')),
			E('div', {'class': 'cbi-map-descr'}, _(
				'bootloader 的更改、备份、还原由 uBootKit U-Boot 侧 failsafe Web 提供。' +
				'本 Linux 系统不提供任何 bootloader/flash 写入路径。'
			)),
			E('h3', {}, _('入口方式')),
			E('ul', {}, [
				E('li', {}, _(
					'当前启动周期内的 failsafe：仅当 U-Boot 已启动 uBootKit 载荷并进入其维护服务时，' +
					'浏览器才可访问 U-Boot 页面；不是每次上电都会自动开放的窗口。'
				)),
				E('li', {}, _(
					'TFTP 加载：在可用的 U-Boot 命令行中先下载载荷，再执行 go 0x9E000000。' +
					'当前镜像不会改写厂商 U-Boot 分区，因此不代表可更新或修复 bootloader。'
				))
			])),
			E('h3', {}, _('安全须知')),
			E('ul', {}, [
				E('li', {}, _('bootloader 区（mtd1，256 KiB @0x00C00000）写入仅在 U-Boot 侧显式确认后进行。')),
				E('li', {}, _('factory 配置 / 校准区（jffs2，mtd2）为禁区，任何路径都不会写入。')),
				E('li', {}, _('环境变量（mtd6）写入同样只走 U-Boot 侧流程，本页无写入口。'))
			]),
			E('h3', {}, _('相关入口')),
			E('ul', {}, [
				E('li', {}, [
					E('a', {'href': '/cgi-bin/luci/admin/status/wixfbr131'}, _('设备信息（WIXFBR-131）'))
				]),
				E('li', {}, [
					E('a', {'href': 'http://192.168.15.1:8080/index.asp', 'target': '_blank'}, _('厂商 Web（:8080）'))
				])
			])
		]);
	},

	handleSave: null,
	handleSaveApply: null,
	handleReset: null
});
