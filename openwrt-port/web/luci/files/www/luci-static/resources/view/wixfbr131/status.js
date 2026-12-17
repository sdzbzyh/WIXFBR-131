'use strict';
'require view';
'require ui';

// WIXFBR-131 设备信息：直连本机 uBootKit CGI（/cgi-bin/ubk/*）读取设备状态，
// 并显示/切换 uBootKit 写入开关（ubootkit.main.*）。全部为同源 fetch，不走 ubus。

function fetchJSON(url) {
	return fetch(url, { cache: 'no-store' }).then(function (r) {
		return r.json();
	});
}

function row(label, value) {
	return E('tr', { 'class': 'tr' }, [
		E('td', { 'class': 'td left', 'style': 'width:33%' }, label),
		E('td', { 'class': 'td left' }, value == null ? '-' : String(value))
	]);
}

function card(title, rows) {
	return E('div', { 'class': 'cbi-section'}, [
		E('h3', {}, title),
		E('table', { 'class': 'table' }, rows)
	]);
}

return view.extend({
	load: function () {
		return Promise.all([
			fetchJSON('/cgi-bin/ubk/sysinfo').catch(function () { return null; }),
			fetchJSON('/cgi-bin/ubk/api/gate').catch(function () { return null; }),
			fetchJSON('/cgi-bin/ubk/network/info').catch(function () { return null; })
		]);
	},

	render: function (data) {
		var info = data[0] && data[0].status === 'success' ? data[0].info : null;
		var gates = data[1] && data[1].status === 'success' ? data[1].info : null;
		var net = data[2] && data[2].status === 'success' ? data[2].info : null;
		var body = [];

		if (!info) {
			body.push(E('p', {}, _('无法读取 /cgi-bin/ubk/sysinfo（uhttpd 或 CGI 未运行）。')));
		} else {
			var b = info.board || {};
			body.push(card(_('设备'), [
				row(_('型号'), 'WIXFBR-131'),
				row(_('主机名'), b.hostname),
				row(_('CPU'), b.cpu + ' (BogoMIPS ' + b.bogomips + ')'),
				row(_('内存'), Math.round((b.mem_total_kb || 0) / 1024) + ' MiB（可用 ' +
					Math.round((b.mem_free_kb || 0) / 1024) + ' MiB）'),
				row(_('运行时长'), Math.round((b.uptime_s || 0) / 60) + ' 分钟'),
				row(_('内核'), b.kernel),
				row(_('U-Boot'), b.uboot)
			]));
			var parts = info.partitions || [];
			body.push(card(_('闪存分区'), [
				E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left' }, 'MTD'),
					E('td', { 'class': 'td left' }, '名称'),
					E('td', { 'class': 'td left' }, '大小')
				])
			].concat(parts.map(function (p) {
				return E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left' }, 'mtd' + p.index),
					E('td', { 'class': 'td left' }, p.name),
					E('td', { 'class': 'td left' }, (p.size / 1048576).toFixed(2) + ' MiB')
				]);
			}))));
		}

		if (net) {
			body.push(card(_('网络'), [
				row(_('接口'), net.iface),
				row(_('IPv4'), net.ipaddr + '/' + net.netmask),
				row(_('网关'), net.gatewayip),
				row(_('MAC'), net.mac)
			]));
		}

		if (gates) {
			var toggles = [
				['write', _('固件/备份写入（plan→token→apply）')],
				['env_write', _('U-Boot 环境变量写入')],
				['webterm_shell', _('Web 终端完整 shell')]
			].map(function (t) {
				var on = gates[t[0]] === '1';
				return E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left', 'style': 'width:50%' }, t[1]),
					E('td', { 'class': 'td left' }, [
						E('button', {
							'class': 'btn cbi-button ' + (on ? 'cbi-button-negative' : 'cbi-button-positive'),
							'click': function (ev) {
								var btn = ev.target;
								btn.disabled = true;
								fetch('/cgi-bin/ubk/api/gate', {
									method: 'POST',
									headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
									body: 'name=' + t[0] + '&value=' + (on ? '0' : '1')
								}).then(function () { location.reload(); });
							}
						}, on ? _('已启用（点击关闭）') : _('已关闭（点击启用）'))
					])
				]);
			});
			body.push(card(_('uBootKit 安全开关（默认全部关闭）'), toggles));
		}

		return E('div', {}, body);
	}
});
