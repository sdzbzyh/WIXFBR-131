'use strict';
'require view';
'require rpc';

// This vendor image has no procd system ubus object; read kernel facts via rpcd.
var readFile = rpc.declare({ object: 'file', method: 'read', params: [ 'path' ], expect: { data: '' } });

function read(path) {
	return readFile(path).then(function (res) { return res.data || ''; }).catch(function () { return ''; });
}

function row(label, value) {
	return E('tr', { 'class': 'tr' }, [
		E('td', { 'class': 'td left', 'style': 'width:33%' }, label),
		E('td', { 'class': 'td left' }, value == null || value === '' ? '-' : String(value))
	]);
}

function card(title, rows) {
	return E('div', { 'class': 'cbi-section' }, [
		E('h3', {}, title),
		E('table', { 'class': 'table' }, rows)
	]);
}

function parseMtd(data) {
	return (data || '').split('\n').slice(1).map(function (line) {
		var m = line.match(/^mtd(\d+):\s*([0-9a-fA-F]+)\s+[0-9a-fA-F]+\s+"([^"]+)"/);
		return m ? { index: m[1], size: parseInt(m[2], 16), name: m[3] } : null;
	}).filter(Boolean);
}

function memValue(data, key) {
	var m = (data || '').match(new RegExp('^' + key + ':\\s+(\\d+)', 'm'));
	return m ? Math.round(parseInt(m[1], 10) / 1024) + ' MiB' : null;
}

return view.extend({
	load: function () {
		return Promise.all([
			read('/proc/sys/kernel/hostname'),
			read('/proc/version'),
			read('/proc/uptime'),
			read('/proc/meminfo'),
			read('/proc/mtd')
		]);
	},

	render: function (data) {
		var uptime = parseFloat((data[2] || '').split(' ')[0]);
		var partitions = parseMtd(data[4]);
		var body = [
			card(_('设备'), [
				row(_('型号'), 'WIXFBR-131'),
				row(_('主机名'), (data[0] || '').trim()),
				row(_('内核'), (data[1] || '').trim()),
				row(_('运行时长'), isFinite(uptime) ? Math.floor(uptime / 60) + ' 分钟' : null)
			]),
			card(_('内存'), [
				row(_('总量'), memValue(data[3], 'MemTotal')),
				row(_('可用'), memValue(data[3], 'MemAvailable') || memValue(data[3], 'MemFree'))
			])
		];

		if (partitions.length)
			body.push(card(_('闪存分区'), [
				E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left' }, 'MTD'),
					E('td', { 'class': 'td left' }, _('名称')),
					E('td', { 'class': 'td left' }, _('大小'))
				])
			].concat(partitions.map(function (p) {
				return E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left' }, 'mtd' + p.index),
					E('td', { 'class': 'td left' }, p.name),
					E('td', { 'class': 'td left' }, (p.size / 1048576).toFixed(2) + ' MiB')
				]);
			}))));

		return E('div', {}, body);
	}
});
