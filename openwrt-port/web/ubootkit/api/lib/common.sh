#!/bin/sh
# uBootKit CGI 公共库（WIXFBR-131 移植版）
# 被 /www/cgi-bin/ubk/** 各端点以 `. "${UBK_COMMON:-/usr/share/ubootkit/common.sh}"` 加载。
# 仅供 uhttpd CGI 调用；所有写入类操作都要求 uci 开关 + 用户显式表单提交。

UBK_ROOT=/tmp/ubk
UBK_WORK="$UBK_ROOT/req.$$"
UBK_UPLOAD="$UBK_ROOT/upload"
UBK_UPLOAD_META="$UBK_ROOT/upload.meta"
UBK_PLAN_DIR="$UBK_ROOT/plan"
UBK_LOG_DIR=/tmp/openwrt
UBK_LOG="$UBK_LOG_DIR/ubootkit.log"

api_init() {
	mkdir -p "$UBK_ROOT" "$UBK_WORK" "$UBK_PLAN_DIR" "$UBK_LOG_DIR" 2>/dev/null
	trap 'rm -rf "$UBK_WORK"' EXIT
}

log_msg() {
	printf '%s %s\n' "$(date '+%F %T' 2>/dev/null)" "$*" >>"$UBK_LOG" 2>/dev/null
}

hdr_json() { printf 'Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n'; }
hdr_text() { printf 'Content-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\n\r\n'; }
hdr_bin()  { printf 'Content-Type: application/octet-stream\r\nContent-Disposition: attachment; filename="%s"\r\n\r\n' "$1"; }

# JSON 字符串转义（\ " 与换行）
jstr() {
	printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' \
		| awk 'BEGIN{ORS="\\n"} {print}' | sed 's/\\n$//'
}

ok_json() { hdr_json; printf '{"status":"success","info":%s}\n' "$1"; }
fail_json() {
	hdr_json
	printf '{"status":"fail","info":{"type":"%s","message":"%s"}}\n' \
		"$(jstr "${1:-error}")" "$(jstr "$2")"
}
ok_text() { hdr_text; printf '%s\n' "$1"; }
fail_status() { # fail_status <code> <text>
	printf 'Status: %s\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n%s\n' "$1" "$2"
}

# ---- 表单/查询参数 ----
load_form() {
	if [ "$REQUEST_METHOD" = "POST" ]; then
		/usr/bin/ubkform --dir "$UBK_WORK" >/dev/null 2>&1 || true
		upload_adopt
	fi
}
# 将本次表单里最大的文件归集为 $UBK_UPLOAD（复制；WORK 副本保留）
upload_adopt() {
	[ -d "$UBK_WORK" ] || return 0
	best=""; bestsz=0
	for f in "$UBK_WORK"/*; do
		[ -f "$f" ] || continue
		sz=$(wc -c <"$f" 2>/dev/null | tr -d ' ')
		[ -z "$sz" ] && sz=0
		if [ "$sz" -gt "$bestsz" ]; then best="$f"; bestsz="$sz"; fi
	done
	[ -n "$best" ] && [ "$bestsz" -gt 0 ] || return 0
	cp "$best" "$UBK_UPLOAD" 2>/dev/null || true
	printf 'name=%s\nsize=%s\nmd5=%s\n' "${best##*/}" "$bestsz" "$(upload_md5)" \
		>"$UBK_UPLOAD_META" 2>/dev/null || true
	return 0
}
fval() { # fval <name> [default]
	if [ -f "$UBK_WORK/$1" ]; then cat "$UBK_WORK/$1"; else printf '%s' "${2:-}"; fi
}
qval() { # qval <name> [default]  — 从 QUERY_STRING 解析
	_v=$(printf '%s' "$QUERY_STRING" | tr '&' '\n' | sed -n "s/^$1=//p" | head -1)
	if [ -n "$_v" ]; then printf '%s' "$_v"; else printf '%s' "${2:-}"; fi
}

# ---- 开关（uci: ubootkit.main.*，默认全部关闭写入）----
gflag() { uci -q get "ubootkit.main.$1"; }

gate_write() {
	[ "$(gflag write)" = "1" ] && return 0
	fail_json write_disabled \
		"写入功能已关闭。请在 LuCI「uBootKit 维护站→设置」中将 ubootkit.main.write 置 1 以显式启用（默认关闭，防止误刷）。"
	exit 0
}
gate_env() {
	[ "$(gflag env_write)" = "1" ] && return 0
	fail_json env_write_disabled \
		"环境变量写入已锁定（ubootkit.main.env_write=0）。本设备 U-Boot 环境区损坏无救砖链，默认只读展示。"
	exit 0
}
gate_shell() {
	[ "$(gflag webterm_shell)" = "1" ] && return 0
	return 1
}

# ---- 令牌（plan→confirm→apply）----
new_token() {
	head -c 16 /dev/urandom 2>/dev/null | md5sum | cut -c1-32
}
token_save() { # token_save <token> <payload...>
	printf '%s\n' "$*" >"$UBK_PLAN_DIR/$1"
}
token_check() { # token_check <token> —— 一次性
	_f="$UBK_PLAN_DIR/$1"
	[ -n "$1" ] && [ -f "$_f" ] || return 1
	cat "$_f"
	rm -f "$_f"
}

# ---- 设备信息助手 ----
proc_field() { sed -n "s/^$2[ \t:]*//p" "$1" 2>/dev/null | head -1; }
mtd_table() { # 输出 JSON 数组元素：{"index":N,"name":"fs0","size":12582912}（busybox 兼容）
	_sep=""
	sed -n 's/^mtd\([0-9]*\): \([0-9a-f]*\) [0-9a-f]* "\(.*\)"$/\1 \2 \3/p' /proc/mtd 2>/dev/null \
	| while read -r idx hex nm; do
		printf '%s{"index":%s,"name":"%s","size":%d}' "$_sep" "$idx" "$nm" "0x$hex"
		_sep=","
	done
}
mtd_size() { # mtd_size <name> → 字节数
	sed -n "s/^mtd\([0-9]*\): \([0-9a-f]*\) [0-9a-f]* \"\(.*\)\"/\2 \3/p" /proc/mtd 2>/dev/null \
		| while read -r hex nm; do
			[ "$nm" = "$1" ] && printf '%d' "0x$hex" && break
		done
}
mtd_dev() { # mtd_dev <name> → /dev/mtdN
	sed -n "s/^mtd\([0-9]*\): [0-9a-f]* [0-9a-f]* \"\(.*\)\"/\1 \2/p" /proc/mtd 2>/dev/null \
		| while read -r idx nm; do
			[ "$nm" = "$1" ] && printf '/dev/mtd%s' "$idx" && break
		done
}

iface_info() { # 第一个有 IPv4 的活动接口
	for i in br0 eth0 bcmlan lan; do
		[ -d "/sys/class/net/$i" ] || continue
		_ip=$(ifconfig "$i" 2>/dev/null | sed -n 's/.*inet addr:\([0-9.]*\).*/\1/p' | head -1)
		[ -n "$_ip" ] && { echo "$i"; return 0; }
	done
	for i in /sys/class/net/*; do
		_n=${i##*/}
		case "$_n" in lo|sit*|veosm*) continue ;; esac
		_ip=$(ifconfig "$_n" 2>/dev/null | sed -n 's/.*inet addr:\([0-9.]*\).*/\1/p' | head -1)
		[ -n "$_ip" ] && { echo "$_n"; return 0; }
	done
	echo br0
}

upload_has() { [ -s "$UBK_UPLOAD" ]; }
upload_md5() { md5sum "$UBK_UPLOAD" 2>/dev/null | cut -d' ' -f1; }
upload_size() { wc -c <"$UBK_UPLOAD" 2>/dev/null | tr -d ' '; }
upload_magic() { head -c 4 "$UBK_UPLOAD" 2>/dev/null; }
