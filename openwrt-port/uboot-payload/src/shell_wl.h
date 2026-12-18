#ifndef UBKK_SHELL_WL_H
#define UBKK_SHELL_WL_H
/* M4：telnetd/webterm 白名单解释器（shell_wl.c）。
 * 介入点=netglue run_command 在 g_cap_on（远端捕获上下文）时路由 shell_exec，
 * vendor 零改动；输出全走载荷 printf（可捕获→回传 socket/HTTP）。 */
int shell_exec(const char *line);
extern struct cmd_tbl_s ubkk_wl_cmds[];
extern const int ubkk_wl_count;

/* 环境 blob 解析（compat_env.c）：回调 name/value；返回解析到的对数 */
int ubkk_env_pairs(void (*cb)(const char *name, const char *val, void *ctx), void *ctx);
#endif
