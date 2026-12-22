/* failsafe_beceem.c — WIXFBR-131 failsafe 备份/恢复/自更新模块（自建）
 *
 *  - GET/POST /sysinfo  → 分区清单（UI 下拉数据源）
 *  - POST /backup       → 流式下载（mode=full|range，target=smem:<分区>|raw:spi）
 *  - GET  /unlock[?pin=]→ 写门解锁页（PIN 印在串口）
 *  - POST /upload       → 第一步：接收 + 校验（不写 flash），回 md5
 *  - POST /result       → 第二步：逐扇区 比对→擦→写→回读校验
 * 两步模型与应答 JSON 对齐 fsdata/main.js。
 * 写白名单 = uboot/fs0/jffs2/env；闪存经 run_command("sf …")（厂商 tftp_* 脚本同径）。 */
#include <common.h>
#include <net.h>
#include <net/tcp.h>
#include <net/httpd.h>
#include <ipq_api.h>
#include "vendor_failsafe/modules.h"

#define PIN_GATE_ENABLED 1
#define PIN_MAX_FAILS    10

extern void md5(const unsigned char *in, unsigned int len, unsigned char out[16]);

/* 分区表 = env mtdparts（BeceemFlash.0/.1）。fs1/reserved1 在第二片，只读备份。 */
static const struct { const char *name; u32 off; u32 size; } g_parts[] = {
    { "fs0",       0x0000000, 0xC00000 },
    { "uboot",     0x0C00000, 0x040000 },
    { "jffs2",     0x0C40000, 0x140000 },
    { "reserved0", 0x0D80000, 0x180000 },
    { "dsd",       0x0F00000, 0x010000 },
    { "dsd1",      0x0F10000, 0x010000 },
    { "env",       0x0F80000, 0x040000 },
    { "cs",        0x0FF0000, 0x010000 },
    { "fs1",       0x1000000, 0xC00000 },
    { "reserved1", 0x1C00000, 0x400000 },
};
#define NPARTS ((int)(sizeof(g_parts) / sizeof(g_parts[0])))
#define CHIP_SIZE 0x1000000u          /* raw:spi = 第一片整片（编程器镜像同尺寸） */

static u32 g_pin = 0;
static int g_write_unlocked = 0;   /* 写门：.bss 垃圾非零=未解锁即放行（2026-12-19 定谳） */
static int g_pin_fails = 0;

int ubkk_write_unlocked(void) { return !PIN_GATE_ENABLED || g_write_unlocked; }

/* ---------- 应答小工具 ---------- */
static void reply_std(struct httpd_response *r, int code, const char *type, const char *body) {
    r->status = HTTP_RESP_STD;
    r->data = body;
    r->size = strlen(body);
    r->info.code = code;
    r->info.content_type = type;
    r->info.content_length = (int)r->size;
    r->info.connection_close = 1;
}

/* ---------- /sysinfo ---------- */
static void sysinfo_handler(enum httpd_uri_handler_status status,
                            struct httpd_request *req,
                            struct httpd_response *resp) {
    static char buf[1536];
    int i, n = 0;
    (void)req;
    /* 框架先回调 NEW 取响应（仍无响应即关连接）；RESPONDING 只用于 CUSTOM 流式 */
    if (status != HTTP_CB_NEW) return;
    n += snprintf(buf + n, sizeof(buf) - n,
        "{\"devices\":{\"spi\":{\"present\":true,\"size\":%u}},"
        "\"partitions\":{\"smem\":{\"present\":true,\"parts\":[", CHIP_SIZE);
    for (i = 0; i < NPARTS; i++)
        n += snprintf(buf + n, sizeof(buf) - n,
            "%s{\"name\":\"%s\",\"start\":%u,\"size\":%u}",
            i ? "," : "", g_parts[i].name, g_parts[i].off, g_parts[i].size);
    snprintf(buf + n, sizeof(buf) - n, "]}}}");
    reply_std(resp, 200, "application/json", buf);
}

static int sf_read(const void *dst, u32 off, u32 len);

/* ---------- /backup 流式 ---------- */
struct bk_state {
    u32 cur, total, base;
    u32 *buf;          /* 256KiB 页 */
    char hdr[256];
};

static void backup_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    if (status == HTTP_CB_NEW) {
        struct httpd_form_value *mode, *target, *start, *size;
        const char *tname, *label;
        struct bk_state *st;
        int i;
        u32 base = 0, len = 0, start_off = 0, want;

        mode = httpd_request_find_value(req, "mode");
        target = httpd_request_find_value(req, "target");
        if (!mode || !mode->data || !target || !target->data) goto bad;

        tname = target->data;
        if (!strcmp(tname, "raw:spi")) {
            label = "spi";
            len = CHIP_SIZE;
        } else {
            if (!strncmp(tname, "smem:", 5)) tname += 5;
            else if (!strncmp(tname, "raw:", 4)) tname += 4;
            for (i = 0; i < NPARTS; i++)
                if (!strcmp(g_parts[i].name, tname)) break;
            if (i == NPARTS) goto bad;
            label = g_parts[i].name;
            base = g_parts[i].off;
            len = g_parts[i].size;
        }

        if (!strcmp(mode->data, "range")) {
            start = httpd_request_find_value(req, "start");
            size = httpd_request_find_value(req, "size");
            if (!start || !start->data || !size || !size->data) goto bad;
            start_off = (u32)simple_strtoul(start->data, 0, 0);
            want = (u32)simple_strtoul(size->data, 0, 0);
            if (!want || start_off >= len || want > len - start_off) goto bad;
        } else {
            want = len;
        }

        st = calloc(1, sizeof(*st));
        if (!st) goto bad;
        st->buf = malloc(256 * 1024);
        if (!st->buf) { free(st); goto bad; }
        st->base = base + start_off;
        st->total = want;
        st->cur = 0;

        snprintf(st->hdr, sizeof(st->hdr),
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: application/octet-stream\r\n"
            "Content-Length: %u\r\n"
            "Content-Disposition: attachment; filename=\"U7_%s@0x%x.bin\"\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n\r\n",
            (int)st->total, label, (int)st->base);
        resp->session_data = st;
        resp->status = HTTP_RESP_CUSTOM;
        resp->data = st->hdr;
        resp->size = strlen(st->hdr);
        return;
    }
    if (status == HTTP_CB_RESPONDING) {
        struct bk_state *st = resp->session_data;
        u32 addr, to_read, in_chip;
        if (!st) { resp->status = HTTP_RESP_NONE; return; }
        to_read = st->total - st->cur;
        if (!to_read) { resp->status = HTTP_RESP_NONE; return; }
        if (to_read > 256 * 1024) to_read = 256 * 1024;
        addr = st->base + st->cur;
        in_chip = CHIP_SIZE - (addr & (CHIP_SIZE - 1u));
        if (to_read > in_chip) to_read = in_chip;     /* 单次读不跨片 */
        if ((!st->cur && run_command("sf probe 0 0 0", 0)) || sf_read(st->buf, addr, to_read)) {
            resp->status = HTTP_RESP_NONE;            /* 截断→浏览器按长度报错 */
            return;
        }
        st->cur += to_read;
        resp->status = HTTP_RESP_CUSTOM;
        resp->data = (const char *)st->buf;
        resp->size = to_read;
        return;
    }
    if (status == HTTP_CB_CLOSED) {
        struct bk_state *st = resp->session_data;
        if (st) { free(st->buf); free(st); resp->session_data = 0; }
        return;
    }
bad:
    reply_std(resp, 400, "application/json",
              "{\"status\":\"fail\",\"info\":{\"message\":\"bad backup request\"}}");
}

/* ---------- 写门 ---------- */
static const char g_unlock_head[] =
    "<!DOCTYPE html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
    "<title>unlock</title><body style='font-family:sans-serif;max-width:32em;margin:2em auto;padding:0 1em'>"
    "<h2>写入解锁 / Unlock</h2>";

static int check_pin(const char *pin) {
    if (g_pin_fails >= PIN_MAX_FAILS) return 0;
    if (pin && *pin && (u32)simple_strtoul(pin, 0, 10) == g_pin) {
        g_write_unlocked = 1;
        printf("[uBootKit] write gate UNLOCKED\n");
        return 1;
    }
    if (++g_pin_fails >= PIN_MAX_FAILS)
        printf("[uBootKit] too many wrong PINs — write gate locked until reboot\n");
    return 0;
}

static void unlock_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    static char page[1024];
    struct httpd_form_value *p;
    int n;
    if (status != HTTP_CB_NEW) return;
    p = httpd_request_find_value(req, "pin");
    n = snprintf(page, sizeof(page), "%s", g_unlock_head);
    if (ubkk_write_unlocked() || (p && check_pin(p->data))) {
        snprintf(page + n, sizeof(page) - n,
            "<p><b>已解锁 / unlocked</b>（本次启动内有效）</p>"
            "<p><a href=/firmware.html>固件 firmware (fs0)</a> · <a href=/uboot.html>U-Boot</a> · "
            "<a href=/env.html>env</a> · <a href=/>首页</a></p>");
        reply_std(resp, 200, "text/html; charset=utf-8", page);
        return;
    }
    snprintf(page + n, sizeof(page) - n,
        "%s<p>输入串口控制台打印的 4 位 PIN（write-gate PIN）。</p>"
        "<form method=get action=/unlock><input name=pin inputmode=numeric maxlength=4 autofocus> "
        "<button>解锁</button></form>",
        g_pin_fails >= PIN_MAX_FAILS ? "<p><b>错误次数过多，重启后再试。</b></p>" :
        p ? "<p><b>PIN 错误 / wrong PIN</b></p>" : "");
    reply_std(resp, p ? 403 : 200, "text/html; charset=utf-8", page);
}

/* ---------- /upload + /result ---------- */
struct up_target {
    const char *key;      /* 主键（formDataKey） */
    const char *name;
    u32 flash_off, flash_size;
    u32 min_sz;
    u8 kind;              /* 0=uboot 1=squashfs 2=jffs2 3=env */
};

static const struct up_target UP_TABLE[] = {
    { "uboot",    "uboot",   0x00C00000, 0x00040000, 0x8000,  0 },
    { "firmware", "fs0",     0x00000000, 0x00C00000, 0x1000,  1 },
    { "jffs2",    "jffs2",   0x00C40000, 0x00140000, 0x1000,  2 },
    { "env",      "env",     0x00F80000, 0x00040000, 0x40000, 3 },
};

/* 别名：main.js 表单键之外的等价名 */
static const char *const UP_ALIAS[] = {
    "uboot", "bootloader", "firmware", "fs0", "rootfs",
    "jffs2", "config", "env", "u-boot-env"
};
static const u8 UP_ALIAS_TGT[] = { 0, 0, 1, 1, 1, 2, 2, 3, 3 };

#define ERASE_BLK   0x40000u
#define VERIFY_BUF  ((u8 *)0x9E500000u)
#define BLOCK_BUF   ((u8 *)0x9E540000u)

static struct {
    const struct up_target *t;   /* 0 = 无待写 */
    const u8 *data;
    u32 size;
    u8 md5[16];
} g_pending = { 0, 0, 0, { 0 } };

struct job {
    int done, reboot;
    char hdr[256];
    char body[768];
};

static void job_fail(struct job *j, const char *type, const char *msg) {
    snprintf(j->body, sizeof(j->body),
             "{\"status\":\"fail\",\"info\":{\"type\":\"%s\",\"message\":\"%s\"}}", type, msg);
    printf("[uBootKit] %s: %s\n", type, msg);
}

static const char g_locked_msg[] =
    "写入已锁定：先打开 /unlock 输入串口上的 PIN，再重新上传 / locked";

static int all_byte(const u8 *p, u32 n, u8 v) {
    u32 i;
    for (i = 0; i < n; i++) if (p[i] != v) return 0;
    return 1;
}

static int has_str(const u8 *p, u32 n, const char *s) {
    u32 i, l = strlen(s);
    for (i = 0; i + l <= n; i++)
        if (p[i] == (u8)s[0] && !memcmp(p + i, s, l)) return 1;
    return 0;
}

static u32 le32(const u8 *p) {
    return p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

static int env_copy_ok(const u8 *c) {
    u32 crc = ((u32)c[0] << 24) | ((u32)c[1] << 16) | ((u32)c[2] << 8) | c[3];
    extern unsigned int crc32(unsigned int crc, const void *buf, unsigned int len);
    return crc32(0, c + 5, 0x20000u - 5u) == crc;
}

/* 返回 0 = 合格；否则为不合格原因 */
static const char *image_problem(const struct up_target *t, const u8 *d, u32 sz) {
    if (sz < t->min_sz) return "文件太小 / too small";
    switch (t->kind) {
    case 0: {
        u32 op = d[0] >> 2;           /* lui/j/jal/addi(u) */
        if (op != 0x0F && op != 0x02 && op != 0x03 && op != 0x08 && op != 0x09)
            return "首指令不是 MIPS 复位代码 / bad reset code";
        if (!has_str(d, sz, "U-Boot "))
            return "不含 U-Boot 版本串 / no U-Boot string";
        return 0;
    }
    case 1:
        if (memcmp(d, "hsqs", 4) || sz < 96)
            return "不是 squashfs（应以 hsqs 开头） / not squashfs";
        if (d[28] != 4 || d[29] != 0)
            return "squashfs 版本不是 4.x / not squashfs 4";
        if (le32(d + 44) || le32(d + 40) > sz)
            return "squashfs 不完整（文件被截断） / truncated";
        return 0;
    case 2:
        if (!(d[0] == 0x19 && d[1] == 0x85) && !all_byte(d, sz, 0xFF))
            return "不是大端 JFFS2（应以 19 85 开头） / not BE jffs2";
        return 0;
    default:
        if (sz != 0x40000u) return "env 镜像须为 256KiB / must be 256 KiB";
        if (!env_copy_ok(d) && !env_copy_ok(d + 0x20000))
            return "env 两个副本 CRC 都不对 / bad env CRC";
        return 0;
    }
}

static void hex16(const u8 *in, char *out) {
    static const char h[] = "0123456789abcdef";
    int i;
    for (i = 0; i < 16; i++) {
        out[2 * i] = h[in[i] >> 4];
        out[2 * i + 1] = h[in[i] & 15];
    }
    out[32] = 0;
}

static void upload_work(struct httpd_request *req, struct job *j) {
    struct httpd_form_value *f = 0, *pin;
    const struct up_target *t = 0;
    const char *why;
    char name[160], hex[33];
    u32 sz;
    int i;

    g_pending.t = 0;
    for (i = 0; i < (int)ARRAY_SIZE(UP_ALIAS_TGT); i++) {
        f = httpd_request_find_value(req, UP_ALIAS[i]);
        if (f && f->data && f->size) { t = &UP_TABLE[UP_ALIAS_TGT[i]]; break; }
    }
    if (!t) {
        job_fail(j, "no_file", "没有收到文件 / no file (uboot|firmware|jffs2|env)");
        return;
    }
    pin = httpd_request_find_value(req, "pin");
    if (!ubkk_write_unlocked() && !(pin && check_pin(pin->data))) {
        job_fail(j, "locked", g_locked_msg);
        return;
    }
    sz = (u32)f->size;
    json_escape(f->filename ? f->filename : "", name, sizeof(name));
    if (sz > t->flash_size) {
        snprintf(j->body, sizeof(j->body),
            "{\"status\":\"fail\",\"info\":{\"type\":\"file_too_big\",\"filename\":\"%s\","
            "\"filesize\":%u,\"partname\":\"%s\",\"partsize\":%u}}",
            name, sz, t->name, t->flash_size);
        return;
    }
    why = image_problem(t, (const u8 *)f->data, sz);
    if (why) {
        snprintf(j->body, sizeof(j->body),
            "{\"status\":\"fail\",\"info\":{\"type\":\"wrong_file_type\",\"expected\":\"%s\","
            "\"actual\":\"%s\"}}", t->name, why);
        printf("[uBootKit] upload %s rejected: %s\n", t->name, why);
        return;
    }
    md5((const unsigned char *)f->data, sz, g_pending.md5);
    g_pending.data = (const u8 *)f->data;
    g_pending.size = sz;
    g_pending.t = t;
    hex16(g_pending.md5, hex);
    printf("[uBootKit] upload ok: %s %u bytes md5=%s (not written yet)\n", t->name, sz, hex);
    snprintf(j->body, sizeof(j->body),
        "{\"status\":\"success\",\"info\":{\"name\":\"%s\",\"type\":\"%s\",\"size\":%u,\"md5\":\"%s\"}}",
        name, t->key, sz, hex);
}

static int sf_read(const void *dst, u32 off, u32 len) {
    char cmd[80];
    snprintf(cmd, sizeof(cmd), "sf read %#x %#x %#x", (int)(u32)dst, (int)off, (int)len);
    return run_command(cmd, 0);
}
static int sf_write(const void *src, u32 off, u32 len) {
    char cmd[80];
    snprintf(cmd, sizeof(cmd), "sf write %#x %#x %#x", (int)(u32)src, (int)off, (int)len);
    return run_command(cmd, 0);
}
/* len 必须 >0 且扇区对齐：厂商 erase 对 len=0 会擦两片，不对齐则向下取整 */
static int sf_erase(u32 off, u32 len) {
    char cmd[80];
    if (!len || (off % ERASE_BLK) || (len % ERASE_BLK)) return -1;
    snprintf(cmd, sizeof(cmd), "sf erase %#x %#x", (int)off, (int)len);
    return run_command(cmd, 0);
}

/* 逐扇区：读旧内容，相同则跳过；否则 擦→写→回读，最多 3 次。
 * 分区尾部超出镜像处置为 0xFF（与整区擦写结果一致）。返回 0 成功；
 * 失败时 *bad = 出错扇区偏移。 */
static int flash_program(const struct up_target *t, const u8 *data, u32 size,
                         u32 *wrote, u32 *skipped, u32 *bad) {
    u32 off, total = t->flash_size / ERASE_BLK;
    *wrote = *skipped = 0;
    *bad = t->flash_off;
    if (!t->flash_size || (t->flash_off % ERASE_BLK) || (t->flash_size % ERASE_BLK) ||
        size > t->flash_size)
        return -1;
    if (run_command("sf probe 0 0 0", 0)) return -1;
    for (off = 0; off < t->flash_size; off += ERASE_BLK) {
        u32 n = off < size ? size - off : 0;
        u32 at = t->flash_off + off;
        int attempt;
        if (n > ERASE_BLK) n = ERASE_BLK;
        if (n) memcpy(BLOCK_BUF, data + off, n);
        memset(BLOCK_BUF + n, 0xFF, ERASE_BLK - n);
        *bad = at;
        if (sf_read(VERIFY_BUF, at, ERASE_BLK)) return -1;
        if (!memcmp(VERIFY_BUF, BLOCK_BUF, ERASE_BLK)) {
            (*skipped)++;
            continue;
        }
        for (attempt = 1; ; attempt++) {
            if (!sf_erase(at, ERASE_BLK) &&
                (!n || !sf_write(BLOCK_BUF, at, ERASE_BLK)) &&
                !sf_read(VERIFY_BUF, at, ERASE_BLK) &&
                !memcmp(VERIFY_BUF, BLOCK_BUF, ERASE_BLK))
                break;
            printf("[uBootKit] %s: sector %#x verify failed (try %d)\n", t->name, at, attempt);
            if (attempt >= 3) return -1;
        }
        (*wrote)++;
        printf("[uBootKit] %s: sector %u/%u written + verified\n", t->name, off / ERASE_BLK + 1, total);
    }
    return 0;
}

static void result_work(struct job *j) {
    const struct up_target *t = g_pending.t;
    u8 now[16];
    u32 wrote, skipped, bad;

    if (!ubkk_write_unlocked()) { job_fail(j, "locked", g_locked_msg); j->reboot = 0; return; }
    if (!t) {
        job_fail(j, "no_upload", "没有待写入的文件，请重新上传 / nothing uploaded");
        j->reboot = 0;
        return;
    }
    md5((const unsigned char *)g_pending.data, g_pending.size, now);
    g_pending.t = 0;                       /* 一次上传只写一次 */
    if (memcmp(now, g_pending.md5, 16)) {
        job_fail(j, "changed", "上传缓冲区已被后续请求覆盖，请重新上传 / buffer changed");
        j->reboot = 0;
        return;
    }
    printf("[uBootKit] writing %s (%u bytes) — do NOT power off\n", t->name, g_pending.size);
    if (flash_program(t, g_pending.data, g_pending.size, &wrote, &skipped, &bad)) {
        char msg[192];
        snprintf(msg, sizeof(msg),
                 "%s 扇区 %#x 写入/校验失败。不要断电，可重新上传重试，或用编程器恢复",
                 t->name, (int)bad);
        job_fail(j, "write_failed", msg);
        j->reboot = 0;
        return;
    }
    printf("[uBootKit] %s done: %u sector(s) written, %u unchanged, verified\n",
           t->name, wrote, skipped);
    snprintf(j->body, sizeof(j->body),
        "{\"status\":\"success\",\"info\":{\"reboot\":%s,\"target\":\"%s\",\"written\":%u,"
        "\"sectors_written\":%u,\"sectors_unchanged\":%u,\"verified\":true}}",
        j->reboot ? "true" : "false", t->name, g_pending.size, wrote, skipped);
}

/* 先发应答头（HTTP/1.0、无长度、发完即关），头被确认后在 RESPONDING 里干活 */
static struct job *job_begin(struct httpd_response *r) {
    struct job *j = calloc(1, sizeof(*j));
    if (!j) {
        reply_std(r, 500, "text/plain", "no memory");
        return 0;
    }
    r->session_data = j;
    r->status = HTTP_RESP_CUSTOM;
    r->info.http_1_0 = 1;
    r->info.content_length = -1;
    r->info.connection_close = 1;
    r->info.content_type = "application/json";
    r->info.code = 200;
    r->size = http_make_response_header(&r->info, j->hdr, sizeof(j->hdr));
    r->data = j->hdr;
    return j;
}

static void upload_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    struct job *j = resp->session_data;
    if (status == HTTP_CB_NEW) {
        /* 表单在 NEW 之后才解析（框架对 /upload 的约定） */
        if (req->method != HTTP_POST) reply_std(resp, 405, "text/plain", "POST only");
        else job_begin(resp);
    } else if (status == HTTP_CB_RESPONDING) {
        if (!j || j->done) { resp->status = HTTP_RESP_NONE; return; }
        j->done = 1;
        upload_work(req, j);
        resp->data = j->body;
        resp->size = strlen(j->body);
    } else if (j) {
        free(j);
        resp->session_data = 0;
    }
}

static void result_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    struct job *j = resp->session_data;
    if (status == HTTP_CB_NEW) {
        struct httpd_form_value *ar;
        if (req->method != HTTP_POST) { reply_std(resp, 405, "text/plain", "POST only"); return; }
        j = job_begin(resp);
        if (!j) return;
        ar = httpd_request_find_value(req, "auto_reboot");
        j->reboot = ar && ar->data && !strcmp(ar->data, "true");
    } else if (status == HTTP_CB_RESPONDING) {
        if (!j || j->done) { resp->status = HTTP_RESP_NONE; return; }
        j->done = 1;
        result_work(j);
        resp->data = j->body;
        resp->size = strlen(j->body);
    } else if (j) {
        int reboot = j->done && j->reboot;
        free(j);
        resp->session_data = 0;
        if (reboot) {                      /* 应答已发完、连接已收尾 */
            tcp_close_all_conn();
            do_reset(NULL, 0, 0, NULL);
        }
    }
}

/* ---------- 注册 ---------- */
void backup_register_uri_handlers(struct httpd_instance *inst) {
    httpd_register_uri_handler(inst, "/backup", &backup_handler, NULL);
}

void sysinfo_register_uri_handlers(struct httpd_instance *inst) {
    httpd_register_uri_handler(inst, "/sysinfo", &sysinfo_handler, NULL);
}

void upgrade_register_uri_handlers(struct httpd_instance *inst) {
#if PIN_GATE_ENABLED
    u32 t = get_ticks();
    g_pin = 1000 + (t % 9000);
    printf("[uBootKit] write-gate PIN: %u  (写入前打开 /unlock?pin=%u)\n",
           (int)g_pin, (int)g_pin);
#endif
    httpd_register_uri_handler(inst, "/upload", &upload_handler, NULL);
    httpd_register_uri_handler(inst, "/unlock", &unlock_handler, NULL);
    httpd_register_uri_handler(inst, "/result", &result_handler, NULL);
}
