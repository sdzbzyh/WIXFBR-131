/*
 * PA-220 R stage: full-image restore (write a dd backup of the whole eMMC
 * back), backup page only.  main.js stays the uBootKit original; this page
 * script owns the extra "write back" card declared in backup.html.
 *
 * Protocol (u-boot/common/cmd_pa220_web.c, "R stage: full-image restore"):
 *   POST /restore/plan   size, length, allow_p2=1, name -> RESTORE-xxxxxxxx,
 *                        segment size, count, verified map, current table
 *   POST /restore/segment?i=&c=<crc32 hex>&t=<token>  raw 16 MiB slice
 *   POST /restore/zero?i=&t=                          all-zero slice
 * Segment 0 (holding LBA 0) goes last; the device writes LBA 0 last of all.
 * Every segment is erased, written and read back on the device.  A re-plan
 * of the same file resumes: verified segments are skipped.
 */
(function () {
    'use strict';

    var STR = {
        en: {
            'restore.title': 'Write back a full eMMC image',
            'restore.hint': 'Writes a full-disk image (for example the eMMC backup downloaded above) back to the eMMC starting at sector 0. <b>Everything on the eMMC, including part2 and the partition table, is replaced.</b> The image is sent in 16 MiB segments, each erased, written and read back; the partition table (sector 0) is written last. If it is interrupted, pick the same file again to resume.',
            'restore.pick': 'Choose image file',
            'restore.label.length': 'Write length',
            'restore.label.mib': 'Length (MiB)',
            'restore.len.parts': 'Up to the end of the last partition in the image',
            'restore.len.file': 'Whole file',
            'restore.len.custom': 'Custom',
            'restore.allow': 'I understand the whole eMMC (including part2 and the partition table) will be overwritten',
            'restore.start': 'Start write-back',
            'restore.stop': 'Stop after this segment',
            'restore.row.file': 'Image file',
            'restore.row.size': 'File size',
            'restore.row.card': 'eMMC capacity',
            'restore.row.ptable': 'Partition table in image',
            'restore.row.write': 'Will write',
            'restore.row.segments': 'Segments',
            'restore.pt.none': 'none found',
            'restore.len.hint': 'Writes {bytes} from sector 0; the rest of the eMMC is left untouched.',
            'restore.err.align': 'The file size is not a multiple of 512 bytes; this is not a disk image.',
            'restore.err.large': 'The write length ({bytes}) is larger than the eMMC ({card}).',
            'restore.err.len': 'Invalid length.',
            'restore.err.storage': 'The eMMC is not readable.',
            'restore.st.plan': 'Planning…',
            'restore.st.resume': 'Resuming: {done}/{n} segments already verified.',
            'restore.st.read': 'Segment {i}/{n}: reading file…',
            'restore.st.send': 'Segment {i}/{n}: sending {pct}%…',
            'restore.st.zero': 'Segment {i}/{n}: all zero, erasing…',
            'restore.st.write': 'Segment {i}/{n}: writing and verifying…',
            'restore.st.retry': 'Segment {i}: connection lost, retrying ({k}/3)…',
            'restore.st.stopped': 'Stopped at {done}/{n} segments. Pick the same file again to resume.',
            'restore.st.fail': 'Failed: {msg}',
            'restore.st.done': 'Write-back complete and verified ({n} segments, {time}). Reboot to use the restored system.',
            'restore.table': 'Partition table now on the eMMC ({fmt})',
            'restore.confirm': 'Overwrite the WHOLE eMMC with {name}?'
        },
        'zh-cn': {
            'restore.title': '写回完整 eMMC 镜像',
            'restore.hint': '把整盘镜像（例如上方下载的 eMMC 完整备份）从 0 扇区起写回 eMMC。<b>eMMC 上的全部内容（包括 part2 和分区表）都会被替换。</b>镜像按 16 MiB 分段发送，每段擦除、写入并回读校验；分区表（0 扇区）最后写入。中途中断时，重新选择同一个文件即可续传。',
            'restore.pick': '选择镜像文件',
            'restore.label.length': '写入长度',
            'restore.label.mib': '长度（MiB）',
            'restore.len.parts': '写到镜像中最后一个分区的末尾',
            'restore.len.file': '整个文件',
            'restore.len.custom': '自定义',
            'restore.allow': '我确认整个 eMMC（包括 part2 和分区表）将被覆盖',
            'restore.start': '开始写回',
            'restore.stop': '本段完成后停止',
            'restore.row.file': '镜像文件',
            'restore.row.size': '文件大小',
            'restore.row.card': 'eMMC 容量',
            'restore.row.ptable': '镜像中的分区表',
            'restore.row.write': '将写入',
            'restore.row.segments': '分段数',
            'restore.pt.none': '未找到',
            'restore.len.hint': '从 0 扇区起写入 {bytes}；其余 eMMC 空间保持不变。',
            'restore.err.align': '文件大小不是 512 字节的整数倍，不是磁盘镜像。',
            'restore.err.large': '写入长度（{bytes}）超过 eMMC 容量（{card}）。',
            'restore.err.len': '长度无效。',
            'restore.err.storage': 'eMMC 不可读。',
            'restore.st.plan': '正在规划…',
            'restore.st.resume': '续传：已有 {done}/{n} 段校验通过。',
            'restore.st.read': '第 {i}/{n} 段：读取文件…',
            'restore.st.send': '第 {i}/{n} 段：发送 {pct}%…',
            'restore.st.zero': '第 {i}/{n} 段：全零，擦除中…',
            'restore.st.write': '第 {i}/{n} 段：写入并校验…',
            'restore.st.retry': '第 {i} 段：连接中断，重试（{k}/3）…',
            'restore.st.stopped': '已停止于 {done}/{n} 段。重新选择同一个文件即可续传。',
            'restore.st.fail': '失败：{msg}',
            'restore.st.done': '写回完成并全部校验通过（{n} 段，用时 {time}）。重启后即使用恢复的系统。',
            'restore.table': 'eMMC 当前分区表（{fmt}）',
            'restore.confirm': '确定用 {name} 覆盖整个 eMMC？'
        }
    };
    if (typeof I18N === 'object' && I18N) {
        Object.keys(STR).forEach(function (lang) {
            if (!I18N[lang])
                return;
            Object.keys(STR[lang]).forEach(function (k) {
                if (I18N[lang][k] === undefined)
                    I18N[lang][k] = STR[lang][k];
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

    function human(b) {
        if (b >= 1073741824)
            return (b / 1073741824).toFixed(2) + ' GiB';
        if (b >= 1048576)
            return (b / 1048576).toFixed(1) + ' MiB';
        if (b >= 1024)
            return (b / 1024).toFixed(1) + ' KiB';
        return b + ' B';
    }

    function $(id) {
        return document.getElementById(id);
    }

    /* ---- CRC32 (IEEE, same as U-Boot crc32()) ---- */
    var CRC_TABLE = (function () {
        var tbl = new Uint32Array(256), c, n, k;

        for (n = 0; n < 256; n++) {
            c = n;
            for (k = 0; k < 8; k++)
                c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
            tbl[n] = c >>> 0;
        }
        return tbl;
    })();

    function crc32(u8) {
        var c = 0xffffffff, i, n = u8.length;

        for (i = 0; i < n; i++)
            c = CRC_TABLE[(c ^ u8[i]) & 0xff] ^ (c >>> 8);
        return (c ^ 0xffffffff) >>> 0;
    }

    function hex8(v) {
        return ('0000000' + (v >>> 0).toString(16)).slice(-8);
    }

    function isZero(buf) {
        var w = new Uint32Array(buf, 0, buf.byteLength >>> 2), i;

        for (i = 0; i < w.length; i++)
            if (w[i])
                return false;
        return true;
    }

    function readSlice(file, a, b) {
        var blob = file.slice(a, b);

        if (blob.arrayBuffer)
            return blob.arrayBuffer();
        return new Promise(function (ok, ko) {
            var fr = new FileReader();

            fr.onload = function () { ok(fr.result); };
            fr.onerror = function () { ko(fr.error); };
            fr.readAsArrayBuffer(blob);
        });
    }

    function le32(u8, o) {
        return (u8[o] | (u8[o + 1] << 8) | (u8[o + 2] << 16) | (u8[o + 3] << 24)) >>> 0;
    }

    function le64(u8, o) {
        return le32(u8, o) + le32(u8, o + 4) * 4294967296;
    }

    /* End (bytes) of the last partition described by the image's own
     * table: MBR primaries + EBR chain, or GPT entries (+ backup GPT).
     * Resolves 0 when no table is found. */
    function imageExtent(file) {
        return readSlice(file, 0, 512 * 34).then(function (buf) {
            var u = new Uint8Array(buf), end = 0, ext = 0, i, e, ty, s, n, ents, sz, cnt;

            if (u.length < 512 || u[510] !== 0x55 || u[511] !== 0xaa)
                return { kind: '', end: 0 };
            if (u[450] === 0xee && u.length >= 512 * 34 &&
                String.fromCharCode.apply(null, u.subarray(512, 520)) === 'EFI PART') {
                ents = le64(u, 512 + 72);
                cnt = le32(u, 512 + 80);
                sz = le32(u, 512 + 84);
                if (ents !== 2 || sz < 128 || cnt * sz > 32 * 512)
                    return { kind: 'GPT', end: 0 };
                for (i = 0; i < cnt; i++) {
                    e = 1024 + i * sz;
                    if (le32(u, e) | le32(u, e + 4) | le32(u, e + 8) | le32(u, e + 12))
                        end = Math.max(end, le64(u, e + 40) + 1);
                }
                /* keep the backup header + entries that follow */
                return { kind: 'GPT', end: end ? (end + 33) * 512 : 0 };
            }
            for (i = 0; i < 4; i++) {
                e = 446 + i * 16;
                ty = u[e + 4];
                s = le32(u, e + 8);
                n = le32(u, e + 12);
                if (!ty || !n)
                    continue;
                end = Math.max(end, s + n);
                if (ty === 0x05 || ty === 0x0f || ty === 0x85)
                    ext = s;
            }
            if (!ext)
                return { kind: 'DOS/MBR', end: end * 512 };
            /* walk the EBR chain for the logical partitions */
            return (function walk(lba, hops) {
                if (hops > 128 || lba * 512 + 512 > file.size)
                    return { kind: 'DOS/MBR', end: end * 512 };
                return readSlice(file, lba * 512, lba * 512 + 512).then(function (b2) {
                    var v = new Uint8Array(b2), nx;

                    if (v[510] !== 0x55 || v[511] !== 0xaa)
                        return { kind: 'DOS/MBR', end: end * 512 };
                    if (v[446 + 4] && le32(v, 446 + 12))
                        end = Math.max(end, lba + le32(v, 446 + 8) + le32(v, 446 + 12));
                    nx = le32(v, 462 + 8);
                    if (!v[462 + 4] || !nx)
                        return { kind: 'DOS/MBR', end: end * 512 };
                    return walk(ext + nx, hops + 1);
                });
            })(ext, 0);
        });
    }

    function tableHtml(title, parts) {
        var h = '<tr><td class="info-label" colspan="4">' + esc(title) + '</td></tr>';

        (parts || []).forEach(function (p) {
            h += '<tr><td class="info-value">p' + p.index + (p.label && p.label !== 'part' + p.index ? ' · ' + esc(p.label) : '') + '</td><td class="info-value">' +
                esc(p.type) + (p.kind === 'LOGICAL' ? ' L' : '') + '</td><td class="info-value">' +
                p.start_lba + '</td><td class="info-value">' + human(p.sectors * 512) + '</td></tr>';
        });
        return h;
    }

    function row(label, value) {
        return '<tr><td class="info-label">' + esc(label) +
            '</td><td class="info-value" colspan="3">' + esc(value) + '</td></tr>';
    }

    function postForm(url, fields) {
        var fd = new FormData();

        Object.keys(fields).forEach(function (k) { fd.append(k, fields[k]); });
        return fetch(url, { method: 'POST', body: fd, cache: 'no-store' })
            .then(function (r) { return r.json(); });
    }

    /* Raw POST with upload progress (fetch has none). */
    function postRaw(url, body, onProgress) {
        return new Promise(function (ok, ko) {
            var x = new XMLHttpRequest();

            x.open('POST', url, true);
            x.timeout = 300000;
            if (onProgress && x.upload)
                x.upload.onprogress = function (ev) {
                    if (ev.lengthComputable)
                        onProgress(ev.loaded / ev.total);
                };
            x.onload = function () {
                var j = null;

                try {
                    j = JSON.parse(x.responseText);
                } catch (e) {
                    j = null;
                }
                if (j)
                    ok(j);
                else
                    ko(new Error('HTTP ' + x.status));
            };
            x.onerror = function () { ko(new Error('network')); };
            x.ontimeout = function () { ko(new Error('timeout')); };
            x.send(body);
        });
    }

    function failMsg(j) {
        var i = j && j.info ? j.info : {};

        return (i.type ? i.type + ': ' : '') + (i.message || 'unknown');
    }

    var R = {
        file: null,
        card: 0,        /* bytes */
        extent: null,   /* {kind, end} */
        running: false,
        stop: false,
        final: ''       /* table shown after completion */
    };

    function setStatus(s, isErr) {
        var el = $('restore_status');

        if (!el)
            return;
        el.textContent = s;
        el.style.color = isErr ? 'var(--danger)' : '';
    }

    function setPct(p) {
        var c = $('restore_circle');

        if (c)
            c.style.setProperty('--percent', String(Math.max(0, Math.min(100, Math.floor(p)))));
    }

    /* Bytes to write from LBA 0 under the current length mode, or -1. */
    function wantLength() {
        var mode = $('restore_len_mode').value, f = R.file, v;

        if (!f)
            return -1;
        if (mode === 'file')
            return f.size;
        if (mode === 'parts')
            return R.extent && R.extent.end ? Math.min(R.extent.end, f.size) : f.size;
        v = parseFloat($('restore_len').value);
        if (!(v > 0))
            return -1;
        v = Math.ceil(v * 1048576 / 512) * 512;
        return Math.min(v, f.size);
    }

    function refresh() {
        var f = R.file, len, ok = true, hint = '', h = '', mode;

        if (!f)
            return;
        if (R.final) {
            $('restore_info').tBodies[0].innerHTML = R.final;
            $('restore_start').disabled = true;
            return;
        }
        mode = $('restore_len_mode').value;
        $('restore_len').disabled = mode !== 'custom' || R.running;
        len = wantLength();
        if (mode !== 'custom')
            $('restore_len').value = len > 0 ? String(+(len / 1048576).toFixed(2)) : '';
        h += row(T('restore.row.file'), f.name);
        h += row(T('restore.row.size'), human(f.size) + ' (' + f.size + ' B)');
        h += row(T('restore.row.card'), R.card ? human(R.card) + ' (' + R.card / 512 + ' sectors)' : '-');
        h += row(T('restore.row.ptable'), R.extent && R.extent.kind ? R.extent.kind +
            (R.extent.end ? ' / ' + human(R.extent.end) : '') : T('restore.pt.none'));
        if (f.size % 512) {
            hint = T('restore.err.align');
            ok = false;
        } else if (len <= 0) {
            hint = T('restore.err.len');
            ok = false;
        } else if (!R.card) {
            hint = T('restore.err.storage');
            ok = false;
        } else if (len > R.card) {
            hint = T('restore.err.large', { bytes: human(len), card: human(R.card) });
            ok = false;
        } else {
            h += row(T('restore.row.write'), human(len) + ' (' + len / 512 + ' sectors)');
            h += row(T('restore.row.segments'), String(Math.ceil(len / 16777216)));
            hint = T('restore.len.hint', { bytes: human(len) });
        }
        $('restore_info').tBodies[0].innerHTML = h;
        $('restore_len_hint').textContent = hint;
        $('restore_len_hint').style.color = ok ? '' : 'var(--danger)';
        $('restore_start').disabled = !ok || !$('restore_allow').checked || R.running;
    }

    function pick(f) {
        if (!f || R.running)
            return;
        R.file = f;
        R.extent = null;
        R.final = '';
        $('restore_body').style.display = '';
        $('restore_progress').style.display = 'none';
        setStatus('');
        $('restore_allow').checked = false;
        Promise.all([
            fetch('/api/storage', { cache: 'no-store' }).then(function (r) {
                return r.json();
            }).then(function (st) {
                R.card = st && st.status === 'success' ? st.info.capacity_sectors * 512 : 0;
            }, function () { R.card = 0; }),
            imageExtent(f).then(function (x) { R.extent = x; }, function () {
                R.extent = { kind: '', end: 0 };
            })
        ]).then(refresh);
        refresh();
    }

    function lock(on) {
        R.running = on;
        $('restore_pick').disabled = on;
        $('restore_len_mode').disabled = on;
        $('restore_allow').disabled = on;
        $('restore_stop').style.display = on ? '' : 'none';
        $('restore_stop').disabled = false;
        refresh();
    }

    function run() {
        var f = R.file, len = wantLength(), plan, token, seg, n, todo = [], k,
            doneBytes = 0, doneSegs = 0, t0 = Date.now();

        if (!f || len <= 0 || !$('restore_allow').checked)
            return;
        if (!window.confirm(T('restore.confirm', { name: f.name })))
            return;
        R.stop = false;
        lock(true);
        $('restore_progress').style.display = '';
        setPct(0);
        setStatus(T('restore.st.plan'));

        function segLen(i) {
            return Math.min(seg, len - i * seg);
        }

        function progress(i, frac) {
            setPct((doneBytes + segLen(i) * frac) * 100 / len);
        }

        function finish(msg, isErr) {
            setStatus(msg, isErr);
            lock(false);
        }

        /* Read + classify segment i: {i, zero, buf, crc}. */
        function prepare(i) {
            return readSlice(f, i * seg, i * seg + segLen(i)).then(function (buf) {
                if (isZero(buf))
                    return { i: i, zero: true };
                return { i: i, zero: false, buf: buf, crc: crc32(new Uint8Array(buf)) };
            });
        }

        function send(p, attempt) {
            var url, req;

            if (p.zero) {
                setStatus(T('restore.st.zero', { i: p.i + 1, n: n }));
                req = postRaw('/restore/zero?i=' + p.i + '&t=' + token, null, null);
            } else {
                setStatus(T('restore.st.send', { i: p.i + 1, n: n, pct: 0 }));
                url = '/restore/segment?i=' + p.i + '&c=' + hex8(p.crc) + '&t=' + token;
                req = postRaw(url, new Blob([p.buf]), function (fr) {
                    progress(p.i, fr * 0.9);
                    if (fr >= 1)
                        setStatus(T('restore.st.write', { i: p.i + 1, n: n }));
                    else
                        setStatus(T('restore.st.send', { i: p.i + 1, n: n, pct: Math.floor(fr * 100) }));
                });
            }
            return req.then(null, function (e) {
                if (attempt >= 3)
                    throw e;
                setStatus(T('restore.st.retry', { i: p.i + 1, k: attempt + 1 }), true);
                return new Promise(function (ok) { setTimeout(ok, 2000); }).then(function () {
                    return send(p, attempt + 1); /* a verified replay is harmless */
                });
            });
        }

        function step(pos, next) {
            var p;

            if (pos >= todo.length)
                return Promise.resolve(null);
            if (R.stop)
                return Promise.resolve('stopped');
            setStatus(T('restore.st.read', { i: todo[pos] + 1, n: n }));
            p = next || prepare(todo[pos]);
            return p.then(function (cur) {
                /* read the next slice while this one is on the wire */
                var nx = pos + 1 < todo.length ? prepare(todo[pos + 1]) : null;

                return send(cur, 0).then(function (j) {
                    if (!j || j.status !== 'success')
                        throw new Error(failMsg(j));
                    doneBytes += segLen(cur.i);
                    doneSegs = j.info ? j.info.done : doneSegs + 1;
                    setPct(doneBytes * 100 / len);
                    cur.buf = null;
                    if (j.info && j.info.complete)
                        return j;
                    return step(pos + 1, nx);
                });
            });
        }

        postForm('/restore/plan', { size: f.size, length: len, allow_p2: '1', name: f.name.slice(0, 31) })
            .then(function (j) {
                var map, i, s;

                if (!j || j.status !== 'success')
                    throw new Error(failMsg(j));
                plan = j.info;
                token = plan.confirm;
                seg = plan.segment;
                n = plan.segments;
                map = plan.map || '';
                for (i = 1; i <= n; i++) {
                    k = i % n; /* 1..n-1, then 0 last */
                    s = parseInt(map.substr((k >> 3) * 2, 2) || '0', 16);
                    if (s & (1 << (k & 7)))
                        doneBytes += segLen(k);
                    else
                        todo.push(k);
                }
                doneSegs = plan.done;
                if (plan.done)
                    setStatus(T('restore.st.resume', { done: plan.done, n: n }));
                setPct(doneBytes * 100 / len);
                return step(0, null);
            })
            .then(function (r) {
                var info = r && r.info, secs = Math.round((Date.now() - t0) / 1000);

                if (r === 'stopped') {
                    finish(T('restore.st.stopped', { done: doneSegs, n: n }));
                    return;
                }
                setPct(100);
                if (info && info.table)
                    R.final = tableHtml(T('restore.table', { fmt: info.format || '' }), info.table);
                finish(T('restore.st.done', {
                    n: n,
                    time: Math.floor(secs / 60) + ':' + ('0' + secs % 60).slice(-2)
                }));
            })
            .then(null, function (e) {
                finish(T('restore.st.fail', { msg: e && e.message ? e.message : String(e) }), true);
            });
    }

    function init() {
        var sec = $('restore_section'), fi = $('restore_file');

        if (!sec || !fi || sec.getAttribute('data-ready'))
            return;
        sec.setAttribute('data-ready', '1');
        if (typeof applyI18n === 'function')
            applyI18n(sec);
        $('restore_pick').addEventListener('click', function () { fi.click(); });
        fi.addEventListener('change', function () {
            pick(fi.files && fi.files[0]);
            fi.value = '';
        });
        $('restore_len_mode').addEventListener('change', refresh);
        $('restore_len').addEventListener('input', refresh);
        $('restore_allow').addEventListener('change', refresh);
        $('restore_start').addEventListener('click', run);
        $('restore_stop').addEventListener('click', function () {
            R.stop = true;
            $('restore_stop').disabled = true;
        });
    }

    /* re-render the dynamic rows when the language changes */
    if (typeof setLang === 'function') {
        var origSetLang = setLang;

        window.setLang = function () {
            var r = origSetLang.apply(this, arguments);

            if (R.file && !R.running && $('restore_info'))
                refresh();
            return r;
        };
    }

    if (document.readyState === 'loading')
        document.addEventListener('DOMContentLoaded', init);
    else
        init();
    window.addEventListener('load', init);
})();
