'use strict';
'require view';
'require fs';
'require ui';
'require rpc';

// PA-220 boot settings (sdzbzyh build): runs /usr/sbin/pa220-boot.

var callReboot = rpc.declare({
	object: 'system',
	method: 'reboot',
	expect: { result: 0 }
});

function status() {
	return fs.exec_direct('/usr/sbin/pa220-boot', [ 'status' ], 'json').catch(function(e) {
		return { error: e.message };
	});
}

function run(args) {
	return fs.exec('/usr/sbin/pa220-boot', args).then(function(res) {
		var out = ((res.stdout || '') + (res.stderr || '')).trim();
		if (res.code !== 0)
			throw new Error(out || _('pa220-boot failed'));
		return out;
	});
}

function row(label, value) {
	return E('tr', { 'class': 'tr' }, [
		E('td', { 'class': 'td left', 'style': 'width:33%' }, label),
		E('td', { 'class': 'td left' }, value)
	]);
}

function kernelText(k) {
	if (!k || !k.present)
		return _('missing');
	var s = '%1024.2mB'.format(k.size);
	if (k.root != null)
		s += ', root=/dev/mmcblk0p' + k.root;
	else
		s += ', ' + _('no patchable command line');
	return s;
}

var layoutText = {
	inroot: _('kernel inside the root partition (/boot)'),
	split: _('separate boot partition (original pa220-install)'),
	unknown: _('no OpenWrt root found')
};

function modeText(st) {
	var p = st.root || '?';
	switch (st.mode) {
	case 'kernel': return _('ext4load p%s:/boot/vmlinux.oct3-mp (falls back to the .bak kernel)').format(p);
	case 'pa220boot': return _('pa220boot mmc 0:%s (root= fixed in RAM, falls back to the .bak kernel)').format(p);
	case 'none': return _('not set');
	default: return _('custom (does not match this system)');
	}
}

function partsTable(st) {
	var rows = [ E('tr', { 'class': 'tr table-titles' }, [
		E('th', { 'class': 'th' }, _('Partition')),
		E('th', { 'class': 'th' }, _('Start')),
		E('th', { 'class': 'th' }, _('Size')),
		E('th', { 'class': 'th' }, _('Contents'))
	]) ];
	(st.parts || []).forEach(function(p) {
		var what = p.type + (p.label ? ' "' + p.label + '"' : '');
		if (p.type === 'extended')
			what = _('extended (holds the logical partitions)');
		if (String(p.index) === String(st.root))
			what = E('strong', {}, what + ' – ' + _('this OpenWrt'));
		else if (st.panos_table && p.type !== 'extended')
			what += ' – ' + _('PAN-OS, never written');
		rows.push(E('tr', { 'class': 'tr' }, [
			E('td', { 'class': 'td' }, 'p' + p.index),
			E('td', { 'class': 'td' }, String(p.start)),
			E('td', { 'class': 'td' }, p.type === 'extended' ? '' : '%1024.2mB'.format(p.sectors * 512)),
			E('td', { 'class': 'td' }, what)
		]));
	});
	return E('table', { 'class': 'table' }, rows);
}

return view.extend({
	load: function() {
		return status();
	},

	act: function(args, msg, reboot) {
		var self = this;
		return run(args).then(function(out) {
			if (reboot) {
				ui.showModal(_('Rebooting…'), [ E('p', { 'class': 'spinning' }, out) ]);
				return callReboot();
			}
			ui.addNotification(null, E('p', msg + ' ' + out), 'info');
			return status().then(function(st) {
				dom_replace(self.node, self.renderBody(st));
			});
		}).catch(function(e) {
			ui.addNotification(null, E('p', e.message), 'error');
		});
	},

	renderBody: function(st) {
		var self = this;

		if (st.error)
			return E('p', { 'class': 'alert-message warning' }, st.error);

		var info = E('table', { 'class': 'table' }, [
			row(_('OpenWrt root'), st.root ? '/dev/mmcblk0p' + st.root : '?'),
			row(_('Layout'), layoutText[st.layout] || st.layout),
			row(_('Running from'), st.running === 'ram' ? _('RAM image') :
				(st.running ? '/dev/mmcblk0p' + st.running : '?')),
			row(_('U-Boot in SPI'), st.uboot || _('not found (stock bootloader?)')),
			row(_('Kernel'), (st.kernel_dir || '') + '/vmlinux.oct3-mp: ' + kernelText(st.kernel)),
			row(_('Backup kernel'), (st.kernel_dir || '') + '/vmlinux.oct3-mp.bak: ' + kernelText(st.backup)),
			row(_('U-Boot environment'), st.env ? _('readable (fw_printenv)') :
				_('not readable – boot settings can only be changed in the U-Boot web UI')),
			st.env ? row(_('bootcmd'), E('code', {}, st.bootcmd || '')) : '',
			st.env ? row(_('Boot mode'), modeText(st)) : '',
			(st.env && st.once) ? row(_('Next boot only'), E('strong', {}, st.once)) : ''
		]);

		var canWrite = st.env && st.layout === 'inroot' && st.root;
		var btns = [];

		if (canWrite) {
			btns.push(E('button', {
				'class': 'cbi-button cbi-button-apply',
				'disabled': (st.mode === 'kernel' || !(st.kernel && st.kernel.present)) ? '' : null,
				'click': ui.createHandlerFn(this, 'act', [ 'default', 'kernel' ], _('Saved.'))
			}, _('Boot mode: ext4load')), ' ');
			btns.push(E('button', {
				'class': 'cbi-button cbi-button-apply',
				'disabled': (st.mode === 'pa220boot' || !st.has_pa220boot) ? '' : null,
				'click': ui.createHandlerFn(this, 'act', [ 'default', 'pa220boot' ], _('Saved.'))
			}, _('Boot mode: pa220boot')), ' ');
		}

		var once = [];
		if (canWrite && st.has_once) {
			once.push(E('button', {
				'class': 'cbi-button cbi-button-action',
				'click': ui.createHandlerFn(this, function() {
					if (!confirm(_('Reboot into the U-Boot web UI (http://192.168.1.1) once?')))
						return;
					return self.act([ 'once', 'web' ], '', true);
				})
			}, _('Reboot into U-Boot web UI')), ' ');
			once.push(E('button', {
				'class': 'cbi-button cbi-button-action',
				'disabled': (st.backup && st.backup.present) ? null : '',
				'click': ui.createHandlerFn(this, function() {
					if (!confirm(_('Reboot once with the backup kernel?')))
						return;
					return self.act([ 'once', 'bak' ], '', true);
				})
			}, _('Reboot with backup kernel')), ' ');
			if (st.once)
				once.push(E('button', {
					'class': 'cbi-button cbi-button-reset',
					'click': ui.createHandlerFn(this, 'act', [ 'once-clear' ], _('Cancelled.'))
				}, _('Cancel pending once')));
		} else if (canWrite) {
			once.push(E('em', {}, _('One-time boot needs a U-Boot that knows pa220_once (sdzbzyh v34d or later).')));
		}

		return E('div', {}, [
			info,
			E('h3', {}, _('eMMC')),
			partsTable(st),
			E('h3', {}, _('Boot mode')),
			E('p', {}, _('Written to the U-Boot environment (bootcmd) with fw_setenv; read back before it counts.')),
			E('div', {}, btns.length ? btns : E('em', {}, _('Not available here.'))),
			E('h3', {}, _('Next boot only')),
			E('div', {}, once)
		]);
	},

	render: function(st) {
		this.node = E('div', {}, this.renderBody(st));
		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('PA-220 Boot')),
			E('div', { 'class': 'cbi-map-descr' },
				_('U-Boot boot settings for this OpenWrt, wherever it is installed on the eMMC. Only the bootcmd and one-time variables are written; no partition is touched.')),
			this.node
		]);
	},

	handleSave: null,
	handleSaveApply: null,
	handleReset: null
});

function dom_replace(node, content) {
	while (node.firstChild)
		node.removeChild(node.firstChild);
	node.appendChild(content);
}
