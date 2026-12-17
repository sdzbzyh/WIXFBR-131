/*
 * ubkform — uBootKit CGI 表单解析助手（WIXFBR-131 移植版）
 *
 * 将 stdin 上的 multipart/form-data（或 x-www-form-urlencoded）请求体
 * 解析为独立字段文件，供 busybox ash CGI 脚本读取；二进制安全（固件上传）。
 *
 * 用法： ubkform --dir <dir> [--max <bytes>]
 *   字段写入 <dir>/<name>（name 仅保留 [A-Za-z0-9_.-]，最长 64）
 *   元信息写入 <dir>/.meta，每行：name\tfilename\tsize
 *   退出码 0=成功 1=参数/IO 错误 2=格式错误
 *
 * 仅在用户浏览器显式操作时由 CGI 调用；无网络监听能力。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <ctype.h>
#include <sys/stat.h>

#define MAX_FIELDS 48
#define NAME_MAX 64

static long g_max = 13000000;

static int sanitize(const char *in, char *out)
{
	int n = 0;
	while (*in && n < NAME_MAX) {
		if (isalnum((unsigned char)*in) || *in == '_' || *in == '.' || *in == '-')
			out[n++] = *in;
		in++;
	}
	out[n] = 0;
	return n;
}

static char *slurp(const char *path, long *len)
{
	FILE *f = fopen(path, "rb");
	char *buf;
	if (!f) return NULL;
	fseek(f, 0, SEEK_END);
	*len = ftell(f);
	fseek(f, 0, SEEK_SET);
	buf = malloc(*len + 1);
	if (!buf) { fclose(f); return NULL; }
	if (fread(buf, 1, *len, f) != (size_t)*len) { fclose(f); free(buf); return NULL; }
	buf[*len] = 0;
	fclose(f);
	return buf;
}

/* 在 haystack[off..len) 中查找 needle，返回偏移或 -1 */
static long find_mem(const char *hay, long off, long len, const char *needle, long nlen)
{
	long i;
	for (i = off; i + nlen <= len; i++) {
		if (hay[i] == needle[0] && !memcmp(hay + i, needle, nlen))
			return i;
	}
	return -1;
}

static int write_field(const char *dir, const char *name, const char *fname,
		       const char *data, long len)
{
	char path[512], sname[NAME_MAX + 1];
	FILE *out;
	if (!sanitize(name, sname) || !sname[0]) return 0;
	snprintf(path, sizeof(path), "%s/%s", dir, sname);
	out = fopen(path, "wb");
	if (!out) return -1;
	if (len > 0 && fwrite(data, 1, len, out) != (size_t)len) { fclose(out); return -1; }
	fclose(out);
	/* 追加元信息 */
	snprintf(path, sizeof(path), "%s/.meta", dir);
	out = fopen(path, "ab");
	if (out) {
		fprintf(out, "%s\t%s\t%ld\n", sname, fname ? fname : "", len);
		fclose(out);
	}
	return 0;
}

static int parse_multipart(const char *dir, char *body, long len,
			   const char *boundary)
{
	char delim[256], pfx[256];
	long blen, pos, next;
	int count = 0;

	blen = (long)strlen(boundary);
	snprintf(delim, sizeof(delim), "--%s", boundary);
	snprintf(pfx, sizeof(pfx), "\r\n--%s", boundary);

	pos = find_mem(body, 0, len, delim, blen + 2);
	if (pos < 0) return 2;

	while (pos >= 0 && count < MAX_FIELDS) {
		long hdr_start, hdr_end, body_start, body_end;
		char headers[2048], name[NAME_MAX * 2] = "", fname[256] = "";
		char *p;

		hdr_start = pos + blen + 2;
		/* 跳过 CRLF */
		if (hdr_start + 2 <= len && !memcmp(body + hdr_start, "\r\n", 2))
			hdr_start += 2;
		hdr_end = find_mem(body, hdr_start, len, "\r\n\r\n", 4);
		if (hdr_end < 0) return 2;
		body_start = hdr_end + 4;

		/* 下一个边界 */
		next = find_mem(body, body_start, len, pfx, blen + 4);
		if (next < 0) {
			/* 结束边界 "--boundary--" */
			next = find_mem(body, body_start, len, delim, blen + 2);
			if (next < 0) return 2;
		}
		body_end = next;
		/* 去掉结尾 CRLF */
		if (body_end >= 2 && !memcmp(body + body_end - 2, "\r\n", 2))
			body_end -= 2;

		long hlen = hdr_end - hdr_start;
		if (hlen > (long)sizeof(headers) - 1) hlen = sizeof(headers) - 1;
		memcpy(headers, body + hdr_start, hlen);
		headers[hlen] = 0;

		p = strstr(headers, "name=\"");
		if (p) {
			p += 6;
			char *q = strchr(p, '"');
			if (q) {
				long n = q - p;
				if (n > (long)sizeof(name) - 1) n = sizeof(name) - 1;
				memcpy(name, p, n);
				name[n] = 0;
			}
		}
		p = strstr(headers, "filename=\"");
		if (p) {
			p += 10;
			char *q = strchr(p, '"');
			if (q) {
				long n = q - p;
				if (n > (long)sizeof(fname) - 1) n = sizeof(fname) - 1;
				memcpy(fname, p, n);
				fname[n] = 0;
			}
		}

		if (name[0])
			write_field(dir, name, fname[0] ? fname : NULL,
				    body + body_start, body_end - body_start);
		count++;

		pos = find_mem(body, body_end, len, delim, blen + 2);
		if (pos < 0) pos = next; /* 最后一段 */
		else if (pos == next) break;
	}
	return 0;
}

static int parse_urlencoded(const char *dir, char *body, long len)
{
	char *s = body, *end = body + len;
	int count = 0;
	while (s < end && count < MAX_FIELDS) {
		char *amp = memchr(s, '&', end - s);
		char *eq = memchr(s, '=', (amp ? amp : end) - s);
		char name[NAME_MAX * 2], value[1 << 16];
		if (!eq) break;
		long nlen = eq - s;
		long vlen = (amp ? amp : end) - (eq + 1);
		if (nlen >= (long)sizeof(name)) nlen = sizeof(name) - 1;
		memcpy(name, s, nlen);
		name[nlen] = 0;
		if (vlen >= (long)sizeof(value)) vlen = sizeof(value) - 1;
		memcpy(value, eq + 1, vlen);
		value[vlen] = 0;
		/* 简单 %XX 解码（对 name/value 原地） */
		write_field(dir, name, NULL, value, vlen);
		count++;
		s = amp ? amp + 1 : end;
	}
	return 0;
}

int main(int argc, char **argv)
{
	const char *dir = NULL;
	char *body;
	long len = 0, total = 0;
	FILE *spool;
	char spool_path[512];
	const char *ctype, *clen_env;

	for (int i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--dir") && i + 1 < argc) dir = argv[++i];
		else if (!strcmp(argv[i], "--max") && i + 1 < argc) g_max = atol(argv[++i]);
	}
	if (!dir) {
		fprintf(stderr, "usage: ubkform --dir DIR [--max BYTES]\n");
		return 1;
	}

	clen_env = getenv("CONTENT_LENGTH");
	if (clen_env) total = atol(clen_env);
	if (total < 0 || total > g_max) {
		fprintf(stderr, "ubkform: content-length %ld out of range (max %ld)\n",
			total, g_max);
		return 1;
	}

	/* 落盘暂存，避免大上传占用 RAM */
	snprintf(spool_path, sizeof(spool_path), "%s/.spool", dir);
	spool = fopen(spool_path, "wb");
	if (!spool) return 1;
	if (total > 0) {
		char buf[16384];
		long remain = total;
		while (remain > 0) {
			size_t want = remain > (long)sizeof(buf) ? sizeof(buf) : (size_t)remain;
			size_t got = fread(buf, 1, want, stdin);
			if (got == 0) break;
			fwrite(buf, 1, got, spool);
			remain -= (long)got;
		}
	} else {
		char buf[16384];
		size_t got;
		while ((got = fread(buf, 1, sizeof(buf), stdin)) > 0) {
			total += (long)got;
			if (total > g_max) { fclose(spool); unlink(spool_path); return 1; }
			fwrite(buf, 1, got, spool);
		}
	}
	fclose(spool);

	body = slurp(spool_path, &len);
	unlink(spool_path);
	if (!body) return 1;

	ctype = getenv("CONTENT_TYPE");
	if (ctype && strstr(ctype, "multipart/form-data")) {
		char *b = strstr(ctype, "boundary=");
		if (!b) { free(body); return 2; }
		b += 9;
		if (*b == '"') b++;
		char bend[256];
		snprintf(bend, sizeof(bend), "%s", b);
		char *q = strpbrk(bend, ";\"\r\n ");
		if (q) *q = 0;
		if (parse_multipart(dir, body, len, bend)) { free(body); return 2; }
	} else {
		parse_urlencoded(dir, body, len);
	}
	free(body);
	return 0;
}
