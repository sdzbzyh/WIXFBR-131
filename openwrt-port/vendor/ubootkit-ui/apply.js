/*
 * PA-220 flashing driver for the uBootKit upload pages (v28c).
 *
 * uBootKit's original flow is: upload -> "Update" / "Update & Reboot"
 * -> POST /result writes the image -> title "UPDATE COMPLETED" plus
 * either the result card (no reboot) or the spinner (reboot).  On the
 * PA-220 POST /result only ARMS a write plan; the image reaches flash
 * through the gated chunk loop (plan -> token -> apply -> per-chunk
 * read-back, whole-region CRC on the last chunk).  This file runs that
 * loop INSIDE the original upload card:
 *
 *   - title/hint: flashing.title.in_progress / flashing.hint.in_progress
 *   - progress:   the card's own #uploadProgress circle (#bar-circle,
 *                 --percent) and #progressStatus -- no extra panels,
 *                 nothing rendered outside #m
 *   - done:       flashing.title.done + flashing.hint.done (reboot,
 *                 spinner) or flashing.hint.continue + #resultSuccess
 *   - failure:    the card's #errorArea (fail.title.update)
 *
 * main.js stays the frozen uBootKit frontend: this file only wraps
 * FileUploadComponent methods on the firmware/uboot pages.  The write
 * starts only from the user's Update click (never from a page load or
 * a poll), and the server re-checks the plan token on every chunk.
 *
 * P3 (firmware page only): an "install options" block inside the
 * card's own #uploadSuccess area (between the file info and the
 * original buttons): target partition, "point bootcmd at it", and an
 * optional repartition panel (/repart/plan -> old/new tables -> user
 * confirms -> /repart/apply with the plan token).  The original Update
 * buttons then post target + set_bootcmd along with auto_reboot.
 * v34 (A6): a target holding an ext filesystem (e.g. the OpenWrt root
 * that pa220-install-p3 put on p3) shows its label and the kernel found
 * on it (/api/systems) and needs an extra "overwrite" tick; the server
 * refuses the raw write without overwrite_fs=true.
 * SPDX-License-Identifier: GPL-2.0+
 */
(function () {
    'use strict';

    if (typeof FileUploadComponent !== 'function')
        return;

    /* Per page: plan/apply endpoints and the byte count apply's
     * next_offset runs up to (eMMC: payload bytes; U-Boot: the whole
     * OCTEON image incl. header). */
    var KINDS = {
        firmware: {
            plan: '/mmc/plan',
            apply: '/mmc/apply',
            total: function (info) { return info.install.payload_size; }
        },
        uboot: {
            plan: '/uboot/plan',
            apply: '/uboot/apply',
            total: function (info) { return info.size; }
        }
    };
    var RETRIES = 3;

    var proto = FileUploadComponent.prototype;
    var origContinue = proto.continue;
    var origShowSuccess = proto.showSuccess;

    function kindOf(comp) {
        var page = comp && comp.options ? comp.options.pageName : '';
        return Object.prototype.hasOwnProperty.call(KINDS, page) ?
            KINDS[page] : null;
    }

    function mib(bytes) {
        return (bytes / 1048576).toFixed(2);
    }

    function setProgress(comp, done, total) {
        var els = comp.elements || {};
        var pct = total > 0 ?
            Math.max(0, Math.min(100, Math.floor(done * 100 / total))) : 0;

        if (els.progressCircle)
            els.progressCircle.style.setProperty('--percent', pct);
        if (els.progressStatus)
            els.progressStatus.textContent =
                mib(Math.min(done, total)) + ' / ' + mib(total) + ' MiB';
    }

    function fail(comp, info) {
        comp.showError('result', info && info.type ? info :
            { type: 'unknown', message: (info && info.message) || '' });
    }

    function finish(comp, reboot, done) {
        var els = comp.elements || {}, st = done && done.bootcmd_state, line;

        comp.setTitleAndHint('flashing.title.done',
            reboot ? 'flashing.hint.done' : 'flashing.hint.continue');
        /* Original uBootKit result presentation: spinner while the
         * device reboots, otherwise the result card with
         * flashing.msg.continue. */
        origShowSuccess.call(comp, 'result', { reboot: reboot });
        /* P3-3: the bootcmd outcome, inside the same result card. */
        if (!reboot && els.resultSuccessInfo && st && st !== 'none') {
            line = document.createElement('p');
            line.className = 'field-hint';
            line.style.wordBreak = 'break-all';
            if (st === 'failed')
                line.style.color = 'var(--danger)';
            line.textContent = T('pa220.res.' + st, { cmd: done.bootcmd || '' });
            els.resultSuccessInfo.appendChild(line);
        }
    }

    function runApply(comp, kind) {
        var reboot = !!comp.pa220AutoReboot;

        comp.isUploading = true;
        comp.setTitleAndHint('flashing.title.in_progress',
                             'flashing.hint.in_progress');
        comp.showElementAndHideOthers('uploadProgress');
        setProgress(comp, 0, 0);

        fetch(kind.plan, { cache: 'no-store' }).then(function (r) {
            return r.json();
        }).then(function (plan) {
            var token, total, offset = 0, tries = 0;

            if (!plan || plan.status !== 'success' || !plan.info ||
                !plan.info.install || !plan.info.install.confirm) {
                fail(comp, plan && plan.info);
                return;
            }
            token = plan.info.install.confirm;
            total = kind.total(plan.info) || 0;
            setProgress(comp, 0, total);

            function retry(info) {
                if (++tries <= RETRIES) {
                    /* Same chunk again: apply is idempotent per offset
                     * and the server replays a completed plan. */
                    setTimeout(step, 1500);
                    return;
                }
                fail(comp, info);
            }

            function step() {
                var fd = new FormData();

                fd.append('confirm', token);
                fd.append('offset', '0x' + offset.toString(16));
                fetch(kind.apply, { method: 'POST', body: fd, cache: 'no-store' })
                    .then(function (r) { return r.json(); })
                    .then(function (a) {
                        var next;

                        tries = 0;
                        if (!a || a.status !== 'success' || !a.info) {
                            fail(comp, a && a.info);
                            return;
                        }
                        next = Number(a.info.next_offset) || 0;
                        setProgress(comp, next, total);
                        if (a.info.done) {
                            if (!a.info.verified) {
                                fail(comp, { type: 'verify_failed',
                                             message: 'read-back verification did not pass' });
                                return;
                            }
                            finish(comp, reboot, a.info);
                            return;
                        }
                        if (next <= offset) {
                            fail(comp, { type: 'unknown',
                                         message: 'apply made no progress at offset ' + offset });
                            return;
                        }
                        offset = next;
                        step();
                    }, function (e) {
                        retry({ type: 'http_error', message: String(e) });
                    });
            }
            step();
        }, function (e) {
            fail(comp, { type: 'http_error', message: String(e) });
        });
    }

    /* ---------------- P3: install options (firmware page) ---------------- */

    var STR = {
        en: {
            'pa220.target': 'Install to partition',
            'pa220.target.none': 'Partition table unreadable: repartition first',
            'pa220.target.small': 'too small',
            'pa220.target.p2': 'protected (PAN-OS rollback)',
            'pa220.target.hint': 'LBA {start}, {size}; image needs {need}',
            'pa220.boot': 'Boot',
            'pa220.boot.check': 'Set bootcmd after writing (disk system first)',
            'pa220.rp.open': 'Repartition…',
            'pa220.rp.close': 'Hide repartition',
            'pa220.rp.region': 'Area to repartition',
            'pa220.rp.r1': 'After p3 (keep p1–p3 and the system on p3)',
            'pa220.rp.r2': 'After p2 (keep p1–p2; new p3 starts at the factory LBA)',
            'pa220.rp.r3': 'Whole disk from 1 MiB (overwrites p1 and the PAN-OS rollback part2)',
            'pa220.rp.free': 'Space in this area: {mib} MiB',
            'pa220.rp.size': 'Size (MiB, empty = rest)',
            'pa220.rp.type': 'Type',
            'pa220.rp.linux': 'Linux (83)',
            'pa220.rp.swap': 'swap (82)',
            'pa220.rp.add': 'Add partition',
            'pa220.rp.del': 'Remove',
            'pa220.rp.allowp2': 'I accept that part2 (the PAN-OS rollback slot) is overwritten',
            'pa220.rp.plan': 'Preview new table',
            'pa220.rp.current': 'Current table',
            'pa220.rp.proposed': 'New table',
            'pa220.rp.affected': 'Data on these partitions becomes inaccessible: {list}',
            'pa220.rp.noaffected': 'No existing partition changes.',
            'pa220.rp.gpt': 'The GPT headers will be erased (the disk becomes MBR).',
            'pa220.rp.ack': 'I have a backup and confirm the new table',
            'pa220.rp.apply': 'Write partition table',
            'pa220.rp.cancel': 'Cancel',
            'pa220.rp.confirm3': 'Overwrite the whole disk including part2? This cannot be undone without a full eMMC backup.',
            'pa220.rp.busy': 'Working…',
            'pa220.rp.done': 'Partition table written and verified. Target set to p{idx}.',
            'pa220.rp.fail': 'Failed: {msg}',
            'pa220.res.saved': 'bootcmd set to: {cmd}',
            'pa220.res.failed': 'Setting bootcmd failed. Set it on the Env page: {cmd}',
            'pa220.fs.warn': 'p{idx} holds an {fs} filesystem{label}{kernel}. Writing the image here destroys it.',
            'pa220.fs.label': ' (label {label})',
            'pa220.fs.kernel': ' with an OpenWrt kernel ({path}, root={root})',
            'pa220.fs.ack': 'Overwrite it',
            'pa220.fs.need': 'The target partition holds a filesystem: tick "Overwrite it" or pick another partition.'
        },
        'zh-cn': {
            'pa220.target': '安装到分区',
            'pa220.target.none': '分区表不可读：请先重新分区',
            'pa220.target.small': '空间不足',
            'pa220.target.p2': '受保护（PAN-OS 回滚）',
            'pa220.target.hint': 'LBA {start}，{size}；镜像需要 {need}',
            'pa220.boot': '开机启动',
            'pa220.boot.check': '写入后设置 bootcmd（优先启动硬盘系统）',
            'pa220.rp.open': '重新分区…',
            'pa220.rp.close': '收起重新分区',
            'pa220.rp.region': '重新分区的范围',
            'pa220.rp.r1': 'p3 之后（保留 p1–p3 和 p3 上的系统）',
            'pa220.rp.r2': 'p2 之后（保留 p1–p2；新 p3 从出厂位置开始）',
            'pa220.rp.r3': '整盘，从 1 MiB 开始（覆盖 p1 和 PAN-OS 回滚分区 part2）',
            'pa220.rp.free': '该范围可用空间：{mib} MiB',
            'pa220.rp.size': '大小（MiB，留空 = 剩余全部）',
            'pa220.rp.type': '类型',
            'pa220.rp.linux': 'Linux (83)',
            'pa220.rp.swap': 'swap (82)',
            'pa220.rp.add': '添加分区',
            'pa220.rp.del': '删除',
            'pa220.rp.allowp2': '我接受覆盖 part2（PAN-OS 回滚分区）',
            'pa220.rp.plan': '预览新分区表',
            'pa220.rp.current': '当前分区表',
            'pa220.rp.proposed': '新分区表',
            'pa220.rp.affected': '以下分区上的数据将不可访问：{list}',
            'pa220.rp.noaffected': '现有分区都不变。',
            'pa220.rp.gpt': '将擦除 GPT 头（磁盘改为 MBR）。',
            'pa220.rp.ack': '我已备份，确认使用新分区表',
            'pa220.rp.apply': '写入分区表',
            'pa220.rp.cancel': '取消',
            'pa220.rp.confirm3': '确定覆盖整盘（包括 part2）吗？没有整盘 eMMC 备份就无法恢复。',
            'pa220.rp.busy': '处理中…',
            'pa220.rp.done': '分区表已写入并校验通过，目标已设为 p{idx}。',
            'pa220.rp.fail': '失败：{msg}',
            'pa220.res.saved': 'bootcmd 已设置为：{cmd}',
            'pa220.res.failed': 'bootcmd 设置失败，请在环境变量页手动设置：{cmd}',
            'pa220.fs.warn': 'p{idx} 上有 {fs} 文件系统{label}{kernel}。写入镜像会把它覆盖。',
            'pa220.fs.label': '（卷标 {label}）',
            'pa220.fs.kernel': '，内含 OpenWrt 内核（{path}，root={root}）',
            'pa220.fs.ack': '确认覆盖',
            'pa220.fs.need': '目标分区上有文件系统：请勾选“确认覆盖”，或换一个分区。'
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

    function human(sectors) {
        var b = sectors * 512;

        if (b >= 1073741824)
            return (b / 1073741824).toFixed(2) + ' GiB';
        return (b / 1048576).toFixed(1) + ' MiB';
    }

    var P2_START = 3968, P2_END = 3968 + 8000064;
    /* Extra /result fields for the next POST from continue(). */
    var pendingResult = null;

    var xo = XMLHttpRequest.prototype.open, xs = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (method, url) {
        this.pa220Url = url;
        return xo.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function (body) {
        if (pendingResult && this.pa220Url === '/result' &&
            typeof FormData === 'function' && body instanceof FormData) {
            Object.keys(pendingResult).forEach(function (k) {
                body.append(k, pendingResult[k]);
            });
            pendingResult = null;
        }
        return xs.apply(this, arguments);
    };

    function postForm(url, fields) {
        var fd = new FormData();

        Object.keys(fields).forEach(function (k) { fd.append(k, fields[k]); });
        return fetch(url, { method: 'POST', body: fd, cache: 'no-store' })
            .then(function (r) { return r.json(); });
    }

    function tableHtml(title, parts, mark) {
        var h = '<table class="info-table"><tbody><tr><td class="info-label" colspan="4">' +
            esc(title) + '</td></tr>';

        (parts || []).forEach(function (p) {
            var td = '<td class="info-value"' +
                (mark && mark.indexOf(p.index) >= 0 ? ' style="color:var(--danger)"' : '') + '>';

            h += '<tr>' + td + 'p' + p.index + (p.label && p.label !== 'part' + p.index ? ' · ' + esc(p.label) : '') + '</td>' + td + esc(p.type) +
                (p.kind === 'LOGICAL' ? ' L' : '') + '</td>' +
                td + p.start_lba + '</td>' + td + human(p.sectors) + '</td></tr>';
        });
        return h + '</tbody></table>';
    }

    function Install(comp) {
        this.comp = comp;
        this.storage = null;
        this.root = null;
    }

    Install.prototype.render = function () {
        var els = this.comp.elements || {}, host = els.uploadSuccess, hint, div;

        if (!host)
            return;
        div = document.getElementById('pa220Install');
        if (div)
            div.parentNode.removeChild(div);
        div = document.createElement('div');
        div.id = 'pa220Install';
        div.style.cssText = 'max-width:600px;margin:0.75rem auto 0;text-align:left;';
        div.innerHTML =
            '<div class="form-row form-row-2">' +
            ' <div class="field"><label for="pa220Target">' + esc(T('pa220.target')) + '</label>' +
            '  <select id="pa220Target" class="field-control"></select>' +
            '  <span class="field-hint" id="pa220TargetHint"></span></div>' +
            ' <div class="field"><label>' + esc(T('pa220.boot')) + '</label>' +
            '  <label style="display:flex;gap:0.5rem;align-items:center;font-weight:400">' +
            '   <input type="checkbox" id="pa220Bootcmd" class="backup-item-checkbox" checked>' +
            '   <span>' + esc(T('pa220.boot.check')) + '</span></label>' +
            '  <span class="field-hint" id="pa220BootHint" style="word-break:break-all"></span></div>' +
            '</div>' +
            '<div class="form-row" id="pa220FsRow" style="display:none">' +
            ' <p class="field-hint" id="pa220FsText" style="color:var(--danger)"></p>' +
            ' <label style="display:flex;gap:0.5rem;align-items:center;color:var(--danger)">' +
            '  <input type="checkbox" id="pa220FsAck" class="backup-item-checkbox">' +
            '  <span>' + esc(T('pa220.fs.ack')) + '</span></label></div>' +
            '<div class="form-row"><button type="button" class="button button-sm" id="pa220RpToggle">' +
            esc(T('pa220.rp.open')) + '</button></div>' +
            '<div id="pa220Rp" style="display:none">' +
            ' <div class="form-row"><div class="field"><label for="pa220Region">' +
            esc(T('pa220.rp.region')) + '</label>' +
            '  <select id="pa220Region" class="field-control">' +
            '   <option value="1">' + esc(T('pa220.rp.r1')) + '</option>' +
            '   <option value="2">' + esc(T('pa220.rp.r2')) + '</option>' +
            '   <option value="3">' + esc(T('pa220.rp.r3')) + '</option>' +
            '  </select><span class="field-hint" id="pa220Free"></span></div></div>' +
            ' <div id="pa220Rows"></div>' +
            ' <div class="form-row" id="pa220P2Row" style="display:none">' +
            '  <label style="display:flex;gap:0.5rem;align-items:center;color:var(--danger)">' +
            '   <input type="checkbox" id="pa220AllowP2" class="backup-item-checkbox">' +
            '   <span>' + esc(T('pa220.rp.allowp2')) + '</span></label></div>' +
            ' <div class="form-actions" style="justify-content:flex-start">' +
            '  <button type="button" class="button button-sm" id="pa220Add">' + esc(T('pa220.rp.add')) + '</button>' +
            '  <button type="button" class="button button-sm" id="pa220Plan">' + esc(T('pa220.rp.plan')) + '</button>' +
            ' </div>' +
            ' <div id="pa220PlanOut"></div>' +
            ' <p class="field-hint" id="pa220RpStatus"></p>' +
            '</div>';
        hint = host.querySelector('.continue-hint');
        host.insertBefore(div, hint || null);
        this.root = div;
        this.bind();
        this.addRow('', '83');
        this.load(0);
    };

    Install.prototype.$ = function (id) {
        return document.getElementById(id);
    };

    Install.prototype.bind = function () {
        var self = this;

        this.$('pa220Target').addEventListener('change', function () {
            self.$('pa220FsAck').checked = false;
            self.updateHints();
        });
        this.$('pa220Bootcmd').addEventListener('change', function () { self.updateHints(); });
        this.$('pa220RpToggle').addEventListener('click', function () {
            var rp = self.$('pa220Rp'), open = rp.style.display === 'none';

            rp.style.display = open ? 'block' : 'none';
            this.textContent = T(open ? 'pa220.rp.close' : 'pa220.rp.open');
        });
        this.$('pa220Region').addEventListener('change', function () {
            self.clearPlan();
            self.updateFree();
        });
        this.$('pa220Add').addEventListener('click', function () {
            if (self.$('pa220Rows').children.length < 8)
                self.addRow('', '83');
        });
        this.$('pa220Plan').addEventListener('click', function () { self.plan(); });
    };

    Install.prototype.addRow = function (size, type) {
        var self = this, row = document.createElement('div');

        row.className = 'form-row form-row-2 pa220-row';
        row.style.gridTemplateColumns = '2fr 1fr auto';
        row.style.alignItems = 'end';
        row.innerHTML =
            '<div class="field"><label>' + esc(T('pa220.rp.size')) + '</label>' +
            ' <input type="number" min="1" class="field-control pa220-size" value="' + esc(size) + '"></div>' +
            '<div class="field"><label>' + esc(T('pa220.rp.type')) + '</label>' +
            ' <select class="field-control pa220-type">' +
            '  <option value="83">' + esc(T('pa220.rp.linux')) + '</option>' +
            '  <option value="82">' + esc(T('pa220.rp.swap')) + '</option></select></div>' +
            '<button type="button" class="button button-sm pa220-del">' + esc(T('pa220.rp.del')) + '</button>';
        row.querySelector('.pa220-type').value = type;
        row.querySelector('.pa220-del').addEventListener('click', function () {
            if (self.$('pa220Rows').children.length > 1)
                row.parentNode.removeChild(row);
            self.clearPlan();
        });
        row.querySelector('.pa220-size').addEventListener('input', function () { self.clearPlan(); });
        row.querySelector('.pa220-type').addEventListener('change', function () { self.clearPlan(); });
        this.$('pa220Rows').appendChild(row);
        this.clearPlan();
    };

    /* (Re)load /api/storage; prefer `want` as the target when it fits. */
    Install.prototype.load = function (want) {
        var self = this;

        return fetch('/api/storage', { cache: 'no-store' }).then(function (r) {
            return r.json();
        }).then(function (st) {
            self.storage = st && st.status === 'success' ? st.info : null;
            self.fillTargets(want);
            self.updateFree();
            /* v34: what the filesystems hold (label / kernel / root=). */
            return fetch('/api/systems', { cache: 'no-store' }).then(function (r) {
                return r.json();
            }).then(function (sy) {
                self.systems = sy && sy.status === 'success' ? sy.info.systems : null;
                self.updateHints();
            }, function () {});
        }, function () {
            self.storage = null;
            self.fillTargets(want);
        });
    };

    Install.prototype.part = function (idx) {
        var parts = this.storage ? this.storage.partitions : [], i;

        for (i = 0; i < parts.length; i++)
            if (parts[i].index === idx)
                return parts[i];
        return null;
    };

    Install.prototype.fillTargets = function (want) {
        var sel = this.$('pa220Target'), st = this.storage, html = '', first = 0, pick = 0;

        if (!sel)
            return;
        if (!st) {
            sel.innerHTML = '<option value="">' + esc(T('pa220.target.none')) + '</option>';
            sel.disabled = true;
            this.updateHints();
            return;
        }
        sel.disabled = false;
        st.partitions.forEach(function (p) {
            var why = '';

            if (p.type !== '0x83')
                return;
            if (st.image_sectors && p.sectors < st.image_sectors)
                why = T('pa220.target.small');
            else if (st.p2_protected && p.start_lba < P2_END &&
                     p.start_lba + p.sectors > P2_START)
                why = T('pa220.target.p2');
            html += '<option value="' + p.index + '"' + (why ? ' disabled' : '') + '>p' +
                p.index + (p.label && p.label !== 'part' + p.index ? ' · ' + esc(p.label) : '') +
                (p.fs ? ' · ' + esc(p.fs) : '') + ' · ' + human(p.sectors) + (why ? ' · ' + esc(why) : '') + '</option>';
            if (!why) {
                if (!first)
                    first = p.index;
                if (p.index === want || (!want && p.index === 3))
                    pick = p.index;
            }
        });
        sel.innerHTML = html;
        if (pick || first)
            sel.value = String(pick || first);
        this.updateHints();
    };

    Install.prototype.updateHints = function () {
        var st = this.storage, sel = this.$('pa220Target'), box = this.$('pa220Bootcmd'),
            p = st && sel && sel.value ? this.part(Number(sel.value)) : null,
            th = this.$('pa220TargetHint'), bh = this.$('pa220BootHint');

        if (!th)
            return;
        this.updateFs(p);
        th.textContent = p ? T('pa220.target.hint', {
            start: p.start_lba, size: human(p.sectors),
            need: human(st.image_sectors || 0) }) : '';
        /* v33: mirrors pa220_web_mmc_point_bootcmd -- the installed disk
         * system (p1 /vmlinux.oct3-mp) first; an ELF written here is the
         * raw fallback. */
        bh.textContent = !box.checked ? '' :
            'ext2load mmc 0:1 0x21000000 /vmlinux.oct3-mp || ' +
            'ext2load mmc 0:1 0x21000000 /vmlinux.oct3-mp.bak; ' +
            'bootoctlinux 0x21000000 numcores=4 endbootargs' +
            (p && st && st.image_bootable ?
                '; mmc read 0x21000000 0x' + p.start_lba.toString(16) + ' 0x' +
                (st.image_sectors || 0).toString(16) +
                ' && bootoctlinux 0x21000000 numcores=4 endbootargs mem=0' : '');
    };

    /* v34 (A6): the overwrite tick for a target holding a filesystem. */
    Install.prototype.fsNeeded = function (p) {
        return !!(p && /^ext[234]$/.test(p.fs || ''));
    };

    Install.prototype.updateFs = function (p) {
        var row = this.$('pa220FsRow'), sys = null, i, label = '', kernel = '';

        if (!row)
            return;
        if (!this.fsNeeded(p)) {
            row.style.display = 'none';
            return;
        }
        for (i = 0; this.systems && i < this.systems.length; i++)
            if (this.systems[i].index === p.index)
                sys = this.systems[i];
        if (p.label && p.label !== 'part' + p.index)
            label = T('pa220.fs.label', { label: p.label });
        if (sys && sys.kernel)
            kernel = T('pa220.fs.kernel', { path: sys.kernel, root: sys.root || '?' });
        this.$('pa220FsText').textContent = T('pa220.fs.warn', {
            idx: p.index, fs: p.fs, label: label, kernel: kernel });
        row.style.display = 'block';
    };

    Install.prototype.fsOk = function () {
        var sel = this.$('pa220Target'),
            p = this.storage && sel && sel.value ? this.part(Number(sel.value)) : null;

        return !this.fsNeeded(p) || this.$('pa220FsAck').checked;
    };

    Install.prototype.regionStart = function (region) {
        var p;

        if (region === '3')
            return 2048;
        p = this.part(region === '1' ? 3 : 2);
        return p ? p.start_lba + p.sectors : 0;
    };

    Install.prototype.updateFree = function () {
        var st = this.storage, region = this.$('pa220Region').value,
            start = this.regionStart(region), free = this.$('pa220Free');

        this.$('pa220P2Row').style.display = region === '3' ? 'block' : 'none';
        free.textContent = st && start ? T('pa220.rp.free', {
            mib: Math.floor((st.capacity_sectors - start) / 2048) }) : '';
    };

    Install.prototype.clearPlan = function () {
        var out = this.$('pa220PlanOut');

        this.planInfo = null;
        if (out)
            out.innerHTML = '';
    };

    Install.prototype.status = function (text, bad) {
        var el = this.$('pa220RpStatus');

        el.textContent = text || '';
        el.style.color = bad ? 'var(--danger)' : '';
    };

    Install.prototype.plan = function () {
        var self = this, sizes = [], types = [], region = this.$('pa220Region').value;

        Array.prototype.forEach.call(this.root.querySelectorAll('.pa220-row'), function (row) {
            sizes.push(String(Number(row.querySelector('.pa220-size').value) || 0));
            types.push(row.querySelector('.pa220-type').value);
        });
        this.clearPlan();
        this.status(T('pa220.rp.busy'));
        postForm('/repart/plan', {
            region: region, sizes: sizes.join(','), types: types.join(','),
            allow_p2: this.$('pa220AllowP2').checked ? '1' : '0'
        }).then(function (r) {
            if (!r || r.status !== 'success') {
                self.status(T('pa220.rp.fail', { msg: (r && r.info && r.info.message) || '?' }), true);
                return;
            }
            self.status('');
            self.showPlan(r.info);
        }, function (e) {
            self.status(T('pa220.rp.fail', { msg: String(e) }), true);
        });
    };

    Install.prototype.showPlan = function (info) {
        var self = this, out = this.$('pa220PlanOut'), aff = info.affected || [], h;

        this.planInfo = info;
        h = tableHtml(T('pa220.rp.current'), info.current, aff) +
            tableHtml(T('pa220.rp.proposed'), info.proposed, null) +
            '<p class="field-hint" style="color:' + (aff.length ? 'var(--danger)' : 'inherit') + '">' +
            esc(aff.length ? T('pa220.rp.affected', {
                list: aff.map(function (i) { return 'p' + i; }).join(', ') }) :
                T('pa220.rp.noaffected')) + '</p>' +
            (info.gpt_wipe ? '<p class="field-hint" style="color:var(--danger)">' +
             esc(T('pa220.rp.gpt')) + '</p>' : '') +
            '<p class="field-hint">' + esc(info.confirm) + '</p>' +
            '<label style="display:flex;gap:0.5rem;align-items:center">' +
            ' <input type="checkbox" id="pa220Ack" class="backup-item-checkbox">' +
            ' <span>' + esc(T('pa220.rp.ack')) + '</span></label>' +
            '<div class="form-actions" style="justify-content:flex-start">' +
            ' <button type="button" class="button button-sm button-danger" id="pa220Apply" disabled>' +
            esc(T('pa220.rp.apply')) + '</button>' +
            ' <button type="button" class="button button-sm" id="pa220Cancel">' +
            esc(T('pa220.rp.cancel')) + '</button></div>';
        out.innerHTML = h;
        this.$('pa220Ack').addEventListener('change', function () {
            self.$('pa220Apply').disabled = !this.checked;
        });
        this.$('pa220Cancel').addEventListener('click', function () { self.clearPlan(); });
        this.$('pa220Apply').addEventListener('click', function () { self.apply(); });
    };

    Install.prototype.apply = function () {
        var self = this, info = this.planInfo, btn = this.$('pa220Apply');

        if (!info)
            return;
        if (info.region === 3 && !window.confirm(T('pa220.rp.confirm3')))
            return;
        btn.disabled = true;
        this.status(T('pa220.rp.busy'));
        postForm('/repart/apply', { confirm: info.confirm }).then(function (r) {
            var want = 0, start, i, parts;

            if (!r || r.status !== 'success' || !r.info || !r.info.verified) {
                self.status(T('pa220.rp.fail', { msg: (r && r.info && r.info.message) || '?' }), true);
                self.clearPlan();
                return;
            }
            /* first Linux partition inside the repartitioned area */
            start = info.region === 3 ? 2048 : self.regionStart(String(info.region));
            parts = r.info.table || [];
            for (i = 0; i < parts.length && !want; i++)
                if (parts[i].type === '0x83' && parts[i].start_lba >= start)
                    want = parts[i].index;
            self.clearPlan();
            self.load(want).then(function () {
                var sel = self.$('pa220Target');

                self.status(T('pa220.rp.done', { idx: sel && sel.value ? sel.value : '?' }));
            });
        }, function (e) {
            self.status(T('pa220.rp.fail', { msg: String(e) }), true);
            self.clearPlan();
        });
    };

    Install.prototype.fields = function () {
        var sel = this.$('pa220Target'), box = this.$('pa220Bootcmd'), ack = this.$('pa220FsAck');

        return {
            target: sel && sel.value ? sel.value : '',
            set_bootcmd: box && box.checked && !box.disabled ? 'true' : 'false',
            overwrite_fs: ack && ack.checked ? 'true' : 'false'
        };
    };

    proto.continue = function (autoRebootAfterSuccess) {
        if (this.pa220Install && !this.pa220Install.fsOk()) {
            window.alert(T('pa220.fs.need'));
            return;
        }
        this.pa220AutoReboot = !!autoRebootAfterSuccess;
        pendingResult = this.pa220Install ? this.pa220Install.fields() : null;
        return origContinue.apply(this, arguments);
    };

    proto.showSuccess = function (type, info) {
        var kind = kindOf(this), rc;

        /* An armed install plan in the /result reply means "write
         * pending": run the chunk loop in the card, then show the
         * original done state. */
        if (type === 'result' && kind && info && info.install) {
            runApply(this, kind);
            return;
        }
        rc = origShowSuccess.apply(this, arguments);
        if (type === 'upload' && this.options && this.options.pageName === 'firmware') {
            this.pa220Install = new Install(this);
            this.pa220Install.render();
        }
        return rc;
    };
})();
