#ifndef COMPAT_COMMAND_H
#define COMPAT_COMMAND_H
#include <common.h>
/* cmd_tbl_s 24B=RE地图 §find_cmd：name@0/max@4/rep@8/cmd@12/usage@16/help@20 */
typedef struct cmd_tbl_s {
    char *name;
    int maxargs;
    int cmd_rep;
    int (*cmd)(struct cmd_tbl_s *, int, int, char *const[]);
    char *usage;
    char *help;
} cmd_tbl_t;
int run_command(const char *cmd, int flag);
#define U_BOOT_CMD(name, maxargs, rep, cmd, usage, help) \
    static cmd_tbl_t __ubk_cmd_##name = { #name, maxargs, rep, cmd, usage, help }

/* ll_entry 宏 → M4 白名单表（shell_wl.c 定义 ubkk_wl_cmds/ubkk_wl_count）。
 * webterm /webterm/cmdlist 的 cmd_start/cmd_items 由此直取白名单。 */
extern struct cmd_tbl_s ubkk_wl_cmds[];
extern const int ubkk_wl_count;
#define ll_entry_start(type, name) ((type *)ubkk_wl_cmds)
#define ll_entry_count(type, name) (ubkk_wl_count)
#endif
