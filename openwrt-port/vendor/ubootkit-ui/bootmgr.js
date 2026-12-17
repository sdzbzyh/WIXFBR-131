/*
 * PA-220 v34: boot manager page script (boot.html only; named bootmgr.js
 * because fsdata symbols drop the extension).
 *
 * GET  /api/systems   every partition holding something bootable: an
 *                     ext2/3/4 filesystem with the OpenWrt kernel
 *                     (/boot/vmlinux.oct3-mp or /vmlinux.oct3-mp, .bak),
 *                     or a raw ELF at the partition start; plus the
 *                     kernel's built-in root= and ready-made bootcmds.
 * POST /boot/plan     target=N, fix_root=1|0 -> bootcmd + token
 * POST /boot/apply    confirm=<token> -> setenv + saveenv + read-back
 *
 * OpenWrt's kernel command line starts with '-' and replaces the bootargs
 * U-Boot passes, so a kernel built for p2 mounts p2 wherever it was
 * loaded from.  "pa220boot mmc 0:N" (U-Boot command) points a single
 * CMDLINE:-root=/dev/mmcblk0p<d> at N in RAM; the file is not modified.
 * Backend: u-boot/common/cmd_pa220_web.c.
 * SPDX-License-Identifier: GPL-2.0+
 */
(function () {
    'use strict';

    var STR = {
        en: {
            'nav.boot': 'Boot Manager',
            'boot.title': 'Boot Manager',
            'boot.hint': 'Systems found on the eMMC. Pick one and save it as the <strong>bootcmd</strong>: it is written to the environment and read back.',
            'boot.current': 'Current bootcmd',
            'boot.none': '(not set: the built-in default runs)',
            'boot.th.pick': 'Pick',
            'boot.th.part': 'Partition',
            'boot.th.fs': 'Content',
            'boot.th.kernel': 'Kernel',
            'boot.th.root': 'root=',
            'boot.empty': 'No bootable system found on the eMMC.',
            'boot.loading': 'Scanning partitions…',
            'boot.elf': 'raw ELF ({size})',
            'boot.nokernel': 'no OpenWrt kernel',
            'boot.unreadable': 'not readable by this U-Boot (ext4 64bit)',
            'boot.root.none': 'not set in the kernel',
            'boot.fix': 'Point root= at p{idx} in RAM when booting (pa220boot)',
            'boot.fix.cant': 'This kernel\'s root= cannot be changed automatically; install a kernel built for p{idx} (pa220-install-p3 patches it).',
            'boot.mismatch': 'This kernel mounts {root} as its root, not p{idx}.',
            'boot.noroot': 'This kernel has no built-in root= and the saved bootcmd passes none: it is probably not an OpenWrt kernel (e.g. the factory one) and will most likely not find its root filesystem.',
            'boot.cmd': 'bootcmd to save',
            'boot.action.refresh': 'Refresh',
            'boot.action.save': 'Save as boot entry',
            'boot.confirm': 'Save this bootcmd?\n\n{cmd}',
            'boot.busy': 'Working…',
            'boot.saved': '✓ Saved and read back: {cmd}',
            'boot.fail': 'Failed: {msg}',
            'boot.warn.1': 'Only the bootcmd variable changes; no partition is written.',
            'boot.warn.2': 'If the chosen system does not start, interrupt autoboot on the serial console and run "pa220 web" to come back here.',
            'boot.warn.3': '"Reset all" on the Env page restores the default chain: p1 (/vmlinux.oct3-mp), then p3 via pa220boot.'
        },
        'zh-cn': {
            'nav.boot': '启动管理',
            'boot.title': '启动管理',
            'boot.hint': 'eMMC 上找到的系统。选择一个并保存为 <strong>bootcmd</strong>：写入环境变量后会回读核对。',
            'boot.current': '当前 bootcmd',
            'boot.none': '（未设置：使用内置默认值）',
            'boot.th.pick': '选择',
            'boot.th.part': '分区',
            'boot.th.fs': '内容',
            'boot.th.kernel': '内核',
            'boot.th.root': 'root=',
            'boot.empty': 'eMMC 上没有找到可启动的系统。',
            'boot.loading': '正在扫描分区…',
            'boot.elf': '原始 ELF（{size}）',
            'boot.nokernel': '没有 OpenWrt 内核',
            'boot.unreadable': '此 U-Boot 无法读取（ext4 64bit）',
            'boot.root.none': '内核未指定',
            'boot.fix': '启动时在内存中把 root= 改为 p{idx}（pa220boot）',
            'boot.fix.cant': '无法自动修改这个内核的 root=；请安装针对 p{idx} 的内核（pa220-install-p3 会修补）。',
            'boot.mismatch': '这个内核会把 {root} 挂载为根分区，而不是 p{idx}。',
            'boot.noroot': '这个内核没有内置 root=，保存的 bootcmd 也不传 root=：它多半不是 OpenWrt 内核（例如原厂内核），按此启动很可能找不到根文件系统。',
            'boot.cmd': '将保存的 bootcmd',
            'boot.action.refresh': '刷新',
            'boot.action.save': '保存为启动项',
            'boot.confirm': '保存这个 bootcmd？\n\n{cmd}',
            'boot.busy': '处理中…',
            'boot.saved': '✓ 已保存并回读一致：{cmd}',
            'boot.fail': '失败：{msg}',
            'boot.warn.1': '只修改 bootcmd 变量，不写任何分区。',
            'boot.warn.2': '所选系统无法启动时，在串口中断自动启动并执行 "pa220 web"，即可回到这里。',
            'boot.warn.3': '环境变量页的“全部重置”会恢复默认启动链：先 p1（/vmlinux.oct3-mp），再用 pa220boot 启动 p3。'
        }
    };
    if (typeof I18N === 'object' && I18N) {
        Object.keys(STR).forEach(function (lang) {
            if (!I18N[lang])
                return;
            Object.keys(STR[lang]).forEach(function (k) {
                I18N[lang][k] = STR[lang][k]; /* this page owns these keys */
            });
        });
    }

    function T(key, vars) {
        var s = typeof t === 'function' ? t(key) : key;

        if (s === key && STR.en[key])
            s = STR.en[key];
        Object.keys(vars || {}).forEach(function (k) {
            s = s.split('{' + k + '}').join(String(vars[k]));
        });
        return s;
    }

    function esc(s) {
        return String(s).replace(/[&<>"']/g, function (c) {
            return '&#' + c.charCodeAt(0) + ';';
        });
    }

    function human(sectors) {
        var b = sectors * 512;

        if (b >= 1073741824)
            return (b / 1073741824).toFixed(2) + ' GiB';
        if (b >= 1048576)
            return (b / 1048576).toFixed(1) + ' MiB';
        return (b / 1024).toFixed(0) + ' KiB';
    }

    function $(id) {
        return document.getElementById(id);
    }

    var B = { systems: [], pick: 0, busy: false };

    function bootable(s) {
        return !!(s.kernel || (s.fs === 'elf' && s.elf_sectors));
    }

    function status(text, bad) {
        var el = $('boot_status');

        el.textContent = text || '';
        el.style.color = bad ? 'var(--danger)' : '';
    }

    function find(idx) {
        var i;

        for (i = 0; i < B.systems.length; i++)
            if (B.systems[i].index === idx)
                return B.systems[i];
        return null;
    }

    function mismatch(s) {
        return s.kernel && s.root_part && s.root_part !== s.index;
    }

    function renderList() {
        var h, any = false;

        h = '<table class="info-table"><tbody><tr>' +
            '<td class="info-label">' + esc(T('boot.th.pick')) + '</td>' +
            '<td class="info-label">' + esc(T('boot.th.part')) + '</td>' +
            '<td class="info-label">' + esc(T('boot.th.fs')) + '</td>' +
            '<td class="info-label">' + esc(T('boot.th.kernel')) + '</td>' +
            '<td class="info-label">' + esc(T('boot.th.root')) + '</td></tr>';
        B.systems.forEach(function (s) {
            var ok = bootable(s), kern, root, style;

            any = any || ok;
            if (s.fs === 'elf')
                kern = s.elf_sectors ? T('boot.elf', { size: human(s.elf_sectors) }) : '—';
            else if (!s.readable)
                kern = T('boot.unreadable');
            else
                kern = s.kernel ? s.kernel + (s.bak ? ' (+ .bak)' : '') : T('boot.nokernel');
            root = s.root || (ok ? T('boot.root.none') : '—');
            style = mismatch(s) ? ' style="color:var(--danger)"' : '';
            h += '<tr><td class="info-value"><input type="radio" name="boot_pick" value="' + s.index + '"' +
                (ok ? '' : ' disabled') + (B.pick === s.index ? ' checked' : '') + '></td>' +
                '<td class="info-value">p' + s.index +
                (s.label && s.label !== 'part' + s.index ? ' · ' + esc(s.label) : '') + ' · ' + human(s.sectors) + '</td>' +
                '<td class="info-value">' + esc(s.fs) + '</td>' +
                '<td class="info-value" style="word-break:break-all">' + esc(kern) + '</td>' +
                '<td class="info-value"' + style + '>' + esc(root) + '</td></tr>';
        });
        h += '</tbody></table>';
        $('boot_list').innerHTML = any || B.systems.length ? h : '';
        if (!any)
            status(T('boot.empty'), false);
        Array.prototype.forEach.call(document.querySelectorAll('input[name="boot_pick"]'), function (r) {
            r.addEventListener('change', function () {
                B.pick = Number(this.value);
                renderDetail(true);
            });
        });
    }

    function renderDetail(fresh) {
        var s = find(B.pick), h = '', fix = $('boot_fix'), useFix;

        if (!s || !bootable(s)) {
            $('boot_detail').innerHTML = '';
            $('boot_save').disabled = true;
            return;
        }
        useFix = fix && !fresh ? fix.checked : !!(mismatch(s) && s.patchable);
        if (mismatch(s))
            h += '<p class="field-hint" style="color:var(--danger)">' +
                esc(T('boot.mismatch', { root: s.root, idx: s.index })) + '</p>';
        else if (s.kernel && !s.root)
            h += '<p class="field-hint" style="color:var(--danger)">' + esc(T('boot.noroot')) + '</p>';
        if (s.kernel) {
            if (s.patchable)
                h += '<label style="display:flex;gap:0.5rem;align-items:center">' +
                    '<input type="checkbox" id="boot_fix" class="backup-item-checkbox"' + (useFix ? ' checked' : '') + '>' +
                    '<span>' + esc(T('boot.fix', { idx: s.index })) + '</span></label>';
            else if (mismatch(s))
                h += '<p class="field-hint" style="color:var(--danger)">' +
                    esc(T('boot.fix.cant', { idx: s.index })) + '</p>';
        }
        h += '<p class="field-hint">' + esc(T('boot.cmd')) + '</p>' +
            '<p class="field-hint" id="boot_cmd" style="word-break:break-all;font-family:monospace"></p>';
        $('boot_detail').innerHTML = h;
        fix = $('boot_fix');
        if (fix)
            fix.addEventListener('change', function () { renderDetail(false); });
        $('boot_cmd').textContent = s.kernel && s.patchable && useFix ? s.bootcmd_fix : s.bootcmd;
        $('boot_save').disabled = B.busy;
    }

    function load() {
        status(T('boot.loading'), false);
        $('boot_save').disabled = true;
        return fetch('/api/systems', { cache: 'no-store' }).then(function (r) {
            return r.json();
        }).then(function (r) {
            if (!r || r.status !== 'success' || !r.info) {
                status(T('boot.fail', { msg: (r && r.info && r.info.message) || '?' }), true);
                return;
            }
            status('', false);
            $('boot_current').textContent = r.info.current || T('boot.none');
            B.systems = r.info.systems || [];
            if (!find(B.pick) || !bootable(find(B.pick)))
                B.pick = 0;
            renderList();
            renderDetail(true);
        }, function (e) {
            status(T('boot.fail', { msg: String(e) }), true);
        });
    }

    function postForm(url, fields) {
        var fd = new FormData();

        Object.keys(fields).forEach(function (k) { fd.append(k, fields[k]); });
        return fetch(url, { method: 'POST', body: fd, cache: 'no-store' })
            .then(function (r) { return r.json(); });
    }

    function save() {
        var s = find(B.pick), fix = $('boot_fix');

        if (!s || B.busy)
            return;
        B.busy = true;
        $('boot_save').disabled = true;
        status(T('boot.busy'), false);
        postForm('/boot/plan', {
            target: String(s.index),
            fix_root: fix && fix.checked ? '1' : '0'
        }).then(function (plan) {
            if (!plan || plan.status !== 'success' || !plan.info) {
                throw new Error((plan && plan.info && plan.info.message) || '?');
            }
            if (!window.confirm(T('boot.confirm', { cmd: plan.info.bootcmd }))) {
                status('', false);
                return null;
            }
            return postForm('/boot/apply', { confirm: plan.info.confirm }).then(function (r) {
                if (!r || r.status !== 'success' || !r.info || !r.info.verified)
                    throw new Error((r && r.info && r.info.message) || '?');
                $('boot_current').textContent = r.info.bootcmd;
                status(T('boot.saved', { cmd: r.info.bootcmd }), false);
            });
        }).then(function () {
            B.busy = false;
            renderDetail(false);
        }, function (e) {
            B.busy = false;
            status(T('boot.fail', { msg: e && e.message ? e.message : String(e) }), true);
            renderDetail(false);
        });
    }

    function init() {
        $('boot_refresh').addEventListener('click', function () { load(); });
        $('boot_save').addEventListener('click', save);
        load();
    }

    if (document.readyState === 'loading')
        document.addEventListener('DOMContentLoaded', init);
    else
        init();
})();
