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

/* ---- saveenv：命令表（vendor 自研 saveenv；不存在则报错→UI 提示 save failed） ---- */
int saveenv(void) {
    return run_command("saveenv", 0);
}

/* ---- getenv_default：Beceem 无编译默认表；返回 NULL→UI 406 no default ---- */
char *getenv_default(const char *name) {
    (void)name;
    return NULL;
}

static int env_run_cmd_fn(void *arg) {
    return run_command((const char *)arg, 0);
}

/* ---- env_export：printenv 捕获 → "name=value\0...\0\0" blob ---- */
int env_export(env_t *env) {
    static char cap[16384];
    unsigned int outlen = 0;
    char *p, *eq, *nl;
    unsigned int n = 0;

    if (!env) return -1;
    memset(env->data, 0, ENV_SIZE);
    call_func_capture(env_run_cmd_fn, (void *)"printenv",
                      cap, sizeof(cap), &outlen);
    cap[outlen < sizeof(cap) ? outlen : sizeof(cap) - 1] = '\0';

    p = cap;
    while (*p && n < ENV_SIZE - 2) {
        nl = strchr(p, '\n');
        if (nl) *nl = '\0';
        eq = strchr(p, '=');
        /* 有效行=name=value（name 无空白、非 [ 前缀的调试行） */
        if (eq && eq != p && p[0] != '[' && p[0] != '#') {
            char *q;
            int ok = 1;
            for (q = p; q < eq; q++)
                if (*q <= ' ' || *q > 0x7e) { ok = 0; break; }
            if (ok) {
                unsigned int l = (unsigned int)strlen(p) + 1;
                if (n + l < ENV_SIZE - 1) {
                    memcpy(env->data + n, p, l);
                    n += l;
                }
            }
        }
        if (!nl) break;
        p = nl + 1;
    }
    env->data[n] = '\0';       /* 双 \0 终止 */
    env->crc = crc32(0, env->data, ENV_SIZE);
    return 0;
}

/* ---- env_import：blob → setenv 重建。
 * 注意：vendor env_restore_handler 写作 `if (env_import(...)) if(!saveenv()) success=true;`
 * 即“真值=成功”——本 shim 顺应其约定：成功返 1、失败返 0（u-boot 原版为 0=成功，已记档）。 */
int env_import(const void *buf, int check) {
    const unsigned char *p = (const unsigned char *)buf;
    const unsigned char *end = p + 4 + ENV_SIZE;
    int count = 0;
    (void)check;
    if (!p) return 0;
    p += 4;                    /* 跳过 crc */
    while (p < end && *p) {
        const unsigned char *eq = p;
        const unsigned char *v;
        char name[128];
        unsigned int nl;
        while (eq < end && *eq && *eq != '=') eq++;
        if (eq >= end || *eq != '=') break;
        nl = (unsigned int)(eq - p);
        if (!nl || nl >= sizeof(name)) return 0;
        memcpy(name, p, nl);
        name[nl] = '\0';
        v = eq + 1;
        setenv(name, (const char *)v);
        count++;
        p = v + strlen((const char *)v) + 1;
        if (p < end && *p == '\0') break;   /* \0\0 终止 */
    }
    return count > 0;
}

/* set_default_env：vendor env.c reset/all 用。Beceem 默认化走命令表
 * `env default -a`（命令存在性=首启验证项 VV-ENV-1）。 */
void set_default_env(const char *s) {
    (void)s;
    printf("[ubkk] set_default_env -> env default -a\n");
    run_command("env default -a", 0);
}
