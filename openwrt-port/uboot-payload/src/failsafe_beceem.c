/* failsafe_beceem.c — WIXFBR-131 failsafe 备份/恢复/自更新模块（自建）
 *
 * 职责（用户明示范围）：bootloader 变更/备份/还原 = U-Boot 侧 failsafe Web。
 *  - GET/POST /sysinfo  → 分区清单（UI 下拉数据源；白名单只读）
 *  - POST /backup       → 流式下载分区（mode=full|range，target=smem:<name>）
 *  - POST /upload       → 恢复/更新 bootloader（key=uboot；PIN 门；只写 uboot 分区）
 *  - POST /result       → 结果应答（reboot:false，重启走 /reboot）
 *  - GET  /unlock?pin=  → 写门解锁（PIN 于串口印出）
 * 契约与 fsdata/main.js 对齐（2026-12-18 逐行核对）。
 * 闪存读写经 run_command("sf …")（与厂商 tftp_uboot 管线同径：probe→erase→write）。 */
#include <common.h>
#include <net.h>
#include <net/httpd.h>
#include "vendor_failsafe/modules.h"

#define PIN_GATE_ENABLED 1

/* U7 闪存布局（RE地图 §flash；fs1=第二闪存待硬件确认，暂不入白名单） */
static const struct { const char *name; u32 off; u32 size; } g_parts[] = {
    { "fs0",       0x000000, 0xC00000 },
    { "uboot",     0xC00000, 0x040000 },
    { "jffs2",     0xC40000, 0x140000 },
    { "reserved0", 0xD80000, 0x200000 },
    { "env",       0xF80000, 0x040000 },
    { "reserved1", 0xFC0000, 0x040000 },
};
#define NPARTS ((int)(sizeof(g_parts) / sizeof(g_parts[0])))

static u32 g_pin;
static int g_write_unlocked;

/* ---------- 小工具 ---------- */
static void reply_json(struct httpd_response *r, int code, const char *body) {
    r->status = HTTP_RESP_STD;
    r->data = body;
    r->size = strlen(body);
    r->info.code = code;
    r->info.content_type = "application/json";
    r->info.content_length = (int)r->size;
    r->info.connection_close = 1;
}

static int sf_read_to(u32 dst, u32 off, u32 len) {
    char cmd[80];
    snprintf(cmd, sizeof(cmd), "sf read %#x %#x %#x", (int)dst, (int)off, (int)len);
    return run_command(cmd, 0);
}

/* ---------- /sysinfo ---------- */
static void sysinfo_handler(enum httpd_uri_handler_status status,
                            struct httpd_request *req,
                            struct httpd_response *resp) {
    static char buf[1024];
    int i, n = 0;
    (void)req;
    if (status != HTTP_CB_RESPONDING) return;
    n += snprintf(buf + n, sizeof(buf) - n,
        "{\"devices\":{\"spi\":{\"present\":true,\"size\":16777216}},"
        "\"partitions\":{\"smem\":{\"present\":true,\"parts\":[");
    for (i = 0; i < NPARTS; i++)
        n += snprintf(buf + n, sizeof(buf) - n,
            "%s{\"name\":\"%s\",\"start\":%u,\"size\":%u}",
            i ? "," : "", g_parts[i].name, g_parts[i].off, g_parts[i].size);
    snprintf(buf + n, sizeof(buf) - n, "]}}}");
    reply_json(resp, 200, buf);
}

/* ---------- /backup 流式 ---------- */
struct bk_state {
    u32 cur, total, base;
    u32 *buf;          /* 256KiB 页 */
    char hdr[256];
    int hdr_len, phase;
};

static void backup_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    if (status == HTTP_CB_NEW) {
        struct httpd_form_value *mode, *target, *start, *size;
        const char *tname;
        struct bk_state *st;
        int i, found = -1;
        u32 start_off = 0, want = 0;

        mode = httpd_request_find_value(req, "mode");
        target = httpd_request_find_value(req, "target");
        if (!mode || !mode->data || !target || !target->data) goto bad;

        tname = target->data;
        if (!strncmp(tname, "smem:", 5)) tname += 5;
        else if (!strncmp(tname, "raw:", 4)) tname += 4;
        for (i = 0; i < NPARTS; i++)
            if (!strcmp(g_parts[i].name, tname)) { found = i; break; }
        if (found < 0) goto bad;

        if (!strcmp(mode->data, "range")) {
            start = httpd_request_find_value(req, "start");
            size = httpd_request_find_value(req, "size");
            if (!start || !start->data || !size || !size->data) goto bad;
            start_off = (u32)simple_strtoul(start->data, 0, 0);
            want = (u32)simple_strtoul(size->data, 0, 0);
            if (!want || start_off + want > g_parts[found].size) goto bad;
        } else {
            start_off = 0;
            want = g_parts[found].size;
        }

        st = calloc(1, sizeof(*st));
        if (!st) goto bad;
        st->buf = malloc(256 * 1024);
        if (!st->buf) { free(st); goto bad; }
        st->base = g_parts[found].off + start_off;
        st->total = want;
        st->cur = 0;

        st->hdr_len = snprintf(st->hdr, sizeof(st->hdr),
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: application/octet-stream\r\n"
            "Content-Length: %u\r\n"
            "Content-Disposition: attachment; filename=\"U7_%s@0x%x.bin\"\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n\r\n",
            (int)st->total, g_parts[found].name, (int)st->base);
        resp->session_data = st;
        resp->status = HTTP_RESP_CUSTOM;
        resp->data = st->hdr;
        resp->size = (u32)st->hdr_len;
        return;
    }
    if (status == HTTP_CB_RESPONDING) {
        struct bk_state *st = resp->session_data;
        u32 to_read;
        if (!st) { resp->status = HTTP_RESP_NONE; return; }
        st->phase = 1;
        to_read = st->total - st->cur;
        if (!to_read) { resp->status = HTTP_RESP_NONE; return; }
        if (to_read > 256 * 1024) to_read = 256 * 1024;
        if (run_command("sf probe 0 0 0", 0) && !st->cur) { resp->status = HTTP_RESP_NONE; return; }
        if (sf_read_to((u32)st->buf, st->base + st->cur, to_read)) {
            resp->status = HTTP_RESP_NONE;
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
        if (st) { free(st->buf); free(st); }
        return;
    }
bad:
    resp->status = HTTP_RESP_STD;
    resp->data = "{\"status\":\"fail\",\"info\":{\"message\":\"bad request\"}}";
    resp->size = strlen(resp->data);
    resp->info.code = 400;
    resp->info.content_type = "application/json";
    resp->info.content_length = (int)resp->size;
}

/* ---------- /upload（key=uboot）+ /unlock + /result ---------- */
static void upload_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    if (status != HTTP_CB_RESPONDING) return;

    {
        struct httpd_form_value *f = httpd_request_find_value(req, "uboot");
        u32 sz, w0;
        static char msg[192];

        if (!f || !f->data || !f->size) {
            reply_json(resp, 400, "{\"status\":\"fail\",\"info\":{\"message\":\"missing uboot file\"}}");
            return;
        }
        if (!g_write_unlocked) {
            reply_json(resp, 403, "{\"status\":\"fail\",\"info\":{\"message\":\"write gate locked; visit /unlock?pin=NNNN (serial)\"}}");
            return;
        }
        sz = (u32)f->size;
        w0 = *(const u32 *)f->data;
        if (sz < 0x8000 || sz > 0x40000) {
            reply_json(resp, 400, "{\"status\":\"fail\",\"info\":{\"message\":\"size not in 32K..256K\"}}");
            return;
        }
        /* 首指令须为 MIPS 复位桩形态（lui/j/jal/addiu） */
        if (((w0 >> 26) & 0x3F) != 0x0F && ((w0 >> 26) & 0x3F) != 0x03 &&
            ((w0 >> 26) & 0x3F) != 0x02 && ((w0 >> 26) & 0x3F) != 0x08) {
            reply_json(resp, 400, "{\"status\":\"fail\",\"info\":{\"message\":\"bad image head\"}}");
            return;
        }
        /* 只写 uboot 分区：probe→erase 0xC00000 0x40000→write（tftp_uboot 管线同径） */
        run_command("sf probe 0 0 0", 0);
        if (run_command("sf erase 0xC00000 0x40000", 0)) {
            reply_json(resp, 500, "{\"status\":\"fail\",\"info\":{\"message\":\"sf erase failed\"}}");
            return;
        }
        snprintf(msg, sizeof(msg), "sf write %#x 0xC00000 %#x", (int)(u32)f->data, (int)sz);
        if (run_command(msg, 0)) {
            reply_json(resp, 500, "{\"status\":\"fail\",\"info\":{\"message\":\"sf write failed\"}}");
            return;
        }
        snprintf(msg, sizeof(msg),
            "{\"status\":\"success\",\"info\":{\"reboot\":false,\"target\":\"uboot\",\"written\":%u}}",
            (int)sz);
        reply_json(resp, 200, msg);
    }
}

static void unlock_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    if (status != HTTP_CB_RESPONDING) return;
    {
        struct httpd_form_value *p = httpd_request_find_value(req, "pin");
        if (p && p->data && (u32)simple_strtoul(p->data, 0, 10) == g_pin) {
            g_write_unlocked = 1;
            reply_json(resp, 200, "{\"status\":\"success\",\"info\":{\"message\":\"write gate open\"}}");
            printf("[uBootKit] write gate UNLOCKED via /unlock\n");
        } else {
            reply_json(resp, 403, "{\"status\":\"fail\",\"info\":{\"message\":\"bad pin\"}}");
        }
    }
}

static void result_handler(enum httpd_uri_handler_status status,
                           struct httpd_request *req,
                           struct httpd_response *resp) {
    (void)req;
    if (status != HTTP_CB_RESPONDING) return;
    reply_json(resp, 200, "{\"status\":\"success\",\"info\":{\"reboot\":false}}");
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
    printf("[uBootKit] write-gate PIN: %u  (维护前访问 /unlock?pin=%u 解锁写入)\n",
           (int)g_pin, (int)g_pin);
#endif
    httpd_register_uri_handler(inst, "/upload", &upload_handler, NULL);
    httpd_register_uri_handler(inst, "/unlock", &unlock_handler, NULL);
    httpd_register_uri_handler(inst, "/result", &result_handler, NULL);
}
