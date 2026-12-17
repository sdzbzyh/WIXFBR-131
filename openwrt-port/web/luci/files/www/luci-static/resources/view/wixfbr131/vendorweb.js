'use strict';
'require view';
'require ui';

// 厂商 Web 入口（lighttpd 已由包装器迁移至 :8080，原页面零改动）。

return view.extend({
	render: function () {
		var url = location.protocol + '//' + location.hostname + ':8080/';
		return E('div', {}, [
			E('p', {}, _('厂商 Web（原厂管理界面）由 lighttpd 在 8080 端口提供，内容未做修改。')),
			E('p', {}, [
				E('button', {
					'class': 'btn cbi-button cbi-button-apply',
					'click': function () { window.open(url, '_blank'); }
				}, _('在新窗口打开厂商 Web'))
			]),
			E('iframe', {
				'src': url,
				'style': 'width:100%;height:70vh;border:1px solid #ccc;border-radius:6px'
			})
		]);
	}
});
