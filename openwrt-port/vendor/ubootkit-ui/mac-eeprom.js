/*
 * PA-220 v31: MAC page adapter (mac.html only).  main.js macManager stays
 * the uBootKit original; this page script adapts it to the PA-220 EEPROM
 * TLV model, where only a BASE address and a COUNT are stored
 * (tuple type 4: base[6] + count; factory count 255).  Every further
 * address is derived as base + i (48-bit, with carry).
 *
 * - Modify enables MAC1 (the base) and the count row only; MAC2..N stay
 *   read-only and follow MAC1 live.
 * - Save sends mac_data=<base> plus mac_count=<count> (the original page
 *   sent the whole visible list, whose length -- at most 16 rows -- was
 *   mistaken for the count and would have cut 255 down to 16).
 * Backend: GET /mac/info -> {part_name,count,base,macs[]};
 *          POST /mac/set  mac_data, mac_count (1..255) -> "ok" after an
 *          EEPROM write + read-back (u-boot/common/cmd_pa220_web.c).
 */
(function () {
    'use strict';

    var STR = {
        en: {
            'mac.hint': 'The PA-220 stores <strong>one base MAC address and a count</strong> in its EEPROM (TLV tuple 4). The other addresses are derived as base + 1, base + 2, …',
            'mac.status.edit_mode': 'Edit mode - change MAC1 (base) and/or the count, then click Save',
            'mac.status.saved': '✓ Written to the EEPROM and verified',
            'mac.label.count': 'Count',
            'mac.count.note': '{shown} of {count} shown',
            'mac.error.count': 'The count must be a whole number from 1 to 255',
            'mac.warn.1': 'Note down the current base MAC and count (or run "tlv_eeprom display" on the serial console) before changing them.',
            'mac.warn.2': 'Only MAC1 (base) and the count are stored; MAC2 onwards are computed from them and cannot be edited on their own.',
            'mac.warn.3': 'Interfaces that are already up keep their old address until the next reboot; the operating system reads the new values on its next boot.',
            'mac.warn.4': 'The base must be a unicast address (first byte even). Duplicate or invalid MAC addresses cause network problems.'
        },
        'zh-cn': {
            'mac.hint': 'PA-220 在 EEPROM（TLV 第 4 类元组）里只保存<strong>一个基址 MAC 和一个数量</strong>，其余地址按 基址 + 1、基址 + 2 … 依次推导。',
            'mac.status.edit_mode': '编辑模式 - 修改 MAC1（基址）和/或数量后点击保存',
            'mac.status.saved': '✓ 已写入 EEPROM 并回读校验通过',
            'mac.label.count': '数量',
            'mac.count.note': '共 {count} 个，显示前 {shown} 个',
            'mac.error.count': '数量必须是 1 到 255 的整数',
            'mac.warn.1': '修改前请记下当前的基址 MAC 和数量（或在串口执行 "tlv_eeprom display"）。',
            'mac.warn.2': 'EEPROM 只保存 MAC1（基址）和数量；MAC2 起由它们推导，不能单独修改。',
            'mac.warn.3': '已经启用的网口在下次重启前仍使用旧地址；操作系统在下次启动时读取新值。',
            'mac.warn.4': '基址必须是单播地址（第一个字节为偶数）。重复或无效的 MAC 会导致网络故障。'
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

    var M = { count: 0, base: '', editing: false, justSaved: false };

    function groups() {
        return document.querySelectorAll('#mac_table_body .mac-input-group');
    }

    function countInput() {
        return document.getElementById('mac_count_input');
    }

    function parseMac(bytes) {
        var v = [], i;

        for (i = 0; i < 6; i++) {
            if (!/^[0-9A-Fa-f]{1,2}$/.test(bytes[i] || ''))
                return null;
            v.push(parseInt(bytes[i], 16));
        }
        return v;
    }

    function addMac(base, n) {
        var out = base.slice(), k, carry = n;

        for (k = 5; k >= 0; k--) {
            var x = out[k] + (carry & 0xff);

            carry = Math.floor(carry / 256) + (x >> 8);
            out[k] = x & 0xff;
        }
        return out;
    }

    function hex2(b) {
        return (b < 16 ? '0' : '') + b.toString(16).toUpperCase();
    }

    /* MAC2..N follow MAC1 */
    function derive() {
        var g = groups(), base;

        if (!g.length || !g[0].inputs)
            return;
        base = parseMac(g[0].inputs.map(function (i) { return i.value; }));
        if (!base)
            return;
        Array.prototype.forEach.call(g, function (grp, idx) {
            var m;

            if (!idx || !grp.inputs)
                return;
            m = addMac(base, idx);
            grp.inputs.forEach(function (inp, k) {
                inp.value = hex2(m[k]);
            });
        });
    }

    function lockDerived() {
        Array.prototype.forEach.call(groups(), function (grp, idx) {
            if (!idx || !grp.inputs)
                return;
            grp.inputs.forEach(function (inp) {
                inp.disabled = true;
                inp.readOnly = true;
            });
        });
    }

    function countNote() {
        var shown = groups().length;

        return M.count > shown ? T('mac.count.note', { count: M.count, shown: shown }) : '';
    }

    /* one extra row in the original table: the stored count */
    function addCountRow() {
        var body = document.getElementById('mac_table_body');
        var row, name, cell, wrap, inp, note;

        if (!body || countInput() || !groups().length)
            return;
        row = document.createElement('tr');
        row.className = 'mac-row mac-count-row';
        name = document.createElement('td');
        name.className = 'mac-name-cell';
        name.setAttribute('data-i18n', 'mac.label.count');
        name.textContent = T('mac.label.count');
        cell = document.createElement('td');
        cell.className = 'mac-input-cell';
        wrap = document.createElement('div');
        wrap.className = 'mac-count-wrap';
        wrap.style.display = 'flex';
        wrap.style.alignItems = 'center';
        wrap.style.gap = '10px';
        inp = document.createElement('input');
        inp.type = 'text';
        inp.inputMode = 'numeric';
        inp.maxLength = 3;
        inp.size = 3;
        inp.id = 'mac_count_input';
        inp.className = 'mac-byte-input';
        inp.style.width = '4.5em';
        inp.value = String(M.count || groups().length);
        inp.disabled = !M.editing;
        inp.readOnly = !M.editing;
        inp.addEventListener('input', function () {
            inp.value = inp.value.replace(/[^0-9]/g, '').slice(0, 3);
            inp.classList.toggle('invalid', !validCount());
        });
        note = document.createElement('span');
        note.id = 'mac_count_note';
        note.className = 'mac-part-label';
        note.textContent = countNote();
        wrap.appendChild(inp);
        wrap.appendChild(note);
        cell.appendChild(wrap);
        row.appendChild(name);
        row.appendChild(cell);
        body.appendChild(row);
    }

    function validCount() {
        var c = countInput(), v;

        if (!c)
            return true;
        v = parseInt(c.value, 10);
        return /^[0-9]{1,3}$/.test(c.value) && v >= 1 && v <= 255;
    }

    /* hook /mac/info (remember base + count) and /mac/set (base + count) */
    var origFetch = window.fetch;

    window.fetch = function (url, opts) {
        var u = typeof url === 'string' ? url : (url && url.url) || '';
        var method = ((opts && opts.method) || 'GET').toUpperCase();

        if (u.indexOf('/mac/set') === 0 && method === 'POST' &&
            opts && opts.body instanceof FormData) {
            var list = String(opts.body.get('mac_data') || '').split(';');
            var c = countInput();

            if (!validCount())
                return Promise.reject(new Error(T('mac.error.count')));
            opts.body.set('mac_data', list[0]);
            if (c)
                opts.body.set('mac_count', String(parseInt(c.value, 10)));
            return origFetch.call(this, url, opts).then(function (r) {
                r.clone().text().then(function (txt) {
                    M.justSaved = r.ok && txt === 'ok';
                }).catch(function () {});
                return r;
            });
        }
        if (u.indexOf('/mac/info') === 0 && method === 'GET') {
            return origFetch.apply(this, arguments).then(function (r) {
                r.clone().json().then(function (d) {
                    M.count = d && typeof d.count === 'number' ? d.count : 0;
                    M.base = (d && d.base) || '';
                    if (M.justSaved) {
                        /* the original page overwrites "saved" with
                         * "cancelled" -> "ready" while it reloads */
                        M.justSaved = false;
                        setTimeout(function () {
                            var st = document.getElementById('mac_status');

                            if (st) {
                                st.textContent = T('mac.status.saved');
                                st.style.color = '';
                            }
                        }, 60);
                    }
                    if (!M.editing) {
                        var c = countInput(), n = document.getElementById('mac_count_note');

                        if (c && M.count)
                            c.value = String(M.count);
                        if (n)
                            n.textContent = countNote();
                    }
                }).catch(function () {});
                return r;
            });
        }
        return origFetch.apply(this, arguments);
    };

    function init() {
        var body = document.getElementById('mac_table_body');
        var mod = document.getElementById('mac_modify_btn');

        if (!body || body.dataset.pa220mac)
            return;
        body.dataset.pa220mac = '1';
        new MutationObserver(function () {
            if (!countInput() && groups().length) {
                M.editing = false;
                addCountRow();
            }
        }).observe(body, { childList: true });
        body.addEventListener('input', function (e) {
            var g = e.target.closest && e.target.closest('.mac-input-group');

            if (g && g === groups()[0])
                derive();
        });
        if (mod) {
            mod.addEventListener('click', function () {
                setTimeout(function () {
                    var c = countInput();

                    M.editing = true;
                    lockDerived();
                    if (c) {
                        c.disabled = false;
                        c.readOnly = false;
                    }
                }, 0);
            });
        }
        addCountRow();
    }

    if (typeof setLang === 'function') {
        var origSetLang = setLang;

        window.setLang = function () {
            var r = origSetLang.apply(this, arguments);
            var n = document.getElementById('mac_count_note');

            if (n)
                n.textContent = countNote();
            return r;
        };
    }

    if (document.readyState === 'loading')
        document.addEventListener('DOMContentLoaded', init);
    else
        init();
    window.addEventListener('load', init);
})();
