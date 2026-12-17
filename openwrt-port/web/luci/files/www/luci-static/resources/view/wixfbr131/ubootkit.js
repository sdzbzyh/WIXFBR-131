'use strict';
'require view';
'require ui';

// uBootKit 维护站入口：内嵌 iframe 预览 + 新窗口打开。
// 站点保持 uBootKit（Argon 风格）原 UI，后端为 /cgi-bin/ubk/*（Linux 侧 CGI）。

return view.extend({
	render: function () {
		return E('div', {}, [
			E('p', {}, _('uBootKit 维护站（保持原 Argon 风格界面）：系统信息 / 环境变量 / MAC / 网络 / 备份 / 固件 / 启动管理 / 日志 / Web 终端。')),
			E('p', {}, [
				E('button', {
					'class': 'btn cbi-button cbi-button-apply',
					'click': function () { window.open('/ubootkit/', '_blank'); }
				}, _('在新窗口打开 uBootKit 维护站'))
			]),
			E('iframe', {
				'src': '/ubootkit/',
				'style': 'width:100%;height:70vh;border:1px solid #ccc;border-radius:6px'
			})
		]);
	}
});
