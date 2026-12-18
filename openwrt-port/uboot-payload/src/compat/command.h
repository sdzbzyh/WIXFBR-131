#ifndef COMPAT_COMMAND_H
#define COMPAT_COMMAND_H
#include <common.h>
typedef struct cmd_tbl_s {
    char *name;
    int maxargs;
    int cmd_rep;
    int (*cmd)(struct cmd_tbl_s *, int, int, char *const[]);
    char *help;
    char *usage;
} cmd_tbl_t;
int run_command(const char *cmd, int flag);
#define U_BOOT_CMD(name, maxargs, rep, cmd, usage, help) \
    static cmd_tbl_t __ubk_cmd_##name = { #name, maxargs, rep, cmd, usage, help }
#endif
