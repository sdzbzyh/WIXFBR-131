/* compat_env.c — env.c（vendor 真源逐字）所需的环境体系 shim。
 * Beceem 环境=自研 setenv/printenv/saveenv 命令体系（RE地图 §12），非 u-boot-2016 env 框架，
 * 故 env_export/env_import 走 printenv 捕获与 setenv 重建；saveenv 走命令表。 */
#include <common.h>
#include <environment.h>
#include <capture.h>

/* ---- strdup ---- */
char *strdup(const char *s) {
    size_t n = strlen(s) + 1;
    char *d = malloc(n);
    if (d) memcpy(d, s, n);
    return d;
}

/* ---- 标准 CRC-32（IEEE，反射，poly 0xEDB88320；u-boot crc32 同规） ---- */
unsigned int crc32(unsigned int crc, const void *buf, unsigned int len) {
    static unsigned int tbl[256];
    static int init;
    const unsigned char *p = (const unsigned char *)buf;
    unsigned int i, j, c;
    if (!init) {
        for (i = 0; i < 256; i++) {
            c = i;
            for (j = 0; j < 8; j++)
                c = (c & 1) ? (0xEDB88320u ^ (c >> 1)) : (c >> 1);
            tbl[i] = c;
        }
        init = 1;
    }
    crc ^= 0xFFFFFFFFu;
    while (len--)
        crc = tbl[(crc ^ *p++) & 0xFF] ^ (crc >> 8);
    return crc ^ 0xFFFFFFFFu;
}

/* ---- saveenv：厂商命令表 saveenv（netglue） ---- */
int saveenv(void) {
    extern int ubkk_saveenv(void);
    return ubkk_saveenv();
}

/* ---- getenv_default：Beceem 无编译默认表；返回 NULL→UI 406 no default ---- */
char *getenv_default(const char *name) {
    (void)name;
    return NULL;
}

struct env_export_st { unsigned char *p; unsigned int n; };

void ubkk_env_export_cb(const char *name, const char *val, void *ctx) {
    struct env_export_st *st = ctx;
    unsigned int ln = (unsigned int)strlen(name), lv = (unsigned int)strlen(val);
    if (st->n + ln + lv + 2 < ENV_SIZE - 2) {
        memcpy(st->p + st->n, name, ln); st->n += ln;
        st->p[st->n++] = '=';
        memcpy(st->p + st->n, val, lv); st->n += lv;
        st->p[st->n++] = '\0';
    }
}

int env_export(env_t *env) {
    unsigned int n = 0;
    if (!env) return -1;
    memset(env->data, 0, ENV_SIZE);
    {
        extern int ubkk_env_pairs(void (*cb)(const char *, const char *, void *), void *);
        struct env_export_st st = { env->data, 0 };
        ubkk_env_pairs(ubkk_env_export_cb, &st);
        n = st.n;
        env->data[n < ENV_SIZE ? n : ENV_SIZE - 1] = '\0';
    }
    env->crc = crc32(0, env->data, ENV_SIZE);
    return 0;
}

/* ---- 恢复：接受本机 env 分区备份（256KiB=A+B 两副本，或单副本 128KiB）。
 * 副本格式 crc32(4)+flags(1)+data(0x1FFFB)（厂商 U-Boot 1.3.4 冗余 env）。
 * 合并语义：只增改备份里有的变量，绝不删除；serial#/baudrate 跳过。
 * 返回写入条数（0=无变化）；-1=无合法副本；-2=某条 setenv 失败。 ---- */
#define COPY_SIZE 0x20000u
#define COPY_DATA (COPY_SIZE - 5u)

static int copy_ok(const unsigned char *b) {
    unsigned int crc = ((unsigned int)b[0] << 24) | ((unsigned int)b[1] << 16) |
                       ((unsigned int)b[2] << 8) | b[3];
    return crc32(0, b + 5, COPY_DATA) == crc;
}

int ubkk_env_restore(const void *buf, unsigned int size) {
    const unsigned char *p = (const unsigned char *)buf, *use = 0, *d, *end;
    int a = 0, b = 0, count = 0;
    if (size != COPY_SIZE && size != COPY_SIZE * 2u) return -1;
    a = copy_ok(p);
    if (size == COPY_SIZE * 2u) b = copy_ok(p + COPY_SIZE);
    if (b && (!a || p[COPY_SIZE + 4] == 1)) use = p + COPY_SIZE;
    else if (a) use = p;
    if (!use) return -1;
    d = use + 5;
    end = use + COPY_SIZE;
    while (d < end && *d) {
        const unsigned char *eq = d, *nxt;
        char name[128];
        unsigned int nl;
        const char *cur;
        while (eq < end && *eq && *eq != '=') eq++;
        for (nxt = eq; nxt < end && *nxt; nxt++) ;
        if (nxt >= end) break;
        nl = (unsigned int)(eq - d);
        if (*eq == '=' && nl && nl < sizeof(name)) {
            memcpy(name, d, nl);
            name[nl] = '\0';
            cur = getenv(name);
            if (strcmp(name, "serial#") && strcmp(name, "baudrate") &&
                (!cur || strcmp(cur, (const char *)eq + 1))) {
                if (setenv(name, (const char *)eq + 1)) return -2;
                count++;
            }
        }
        d = nxt + 1;
    }
    return count;
}
