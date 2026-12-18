#ifndef COMPAT_CAPTURE_H
#define COMPAT_CAPTURE_H
#include <common.h>
/* 等价物：执行 fn(arg) 并捕获输出到 buf（netglue.c 实现） */
typedef int (*ubk_cap_fn_t)(void *);
void call_func_capture(ubk_cap_fn_t fn, void *arg, char *buf,
                       unsigned int bufsz, unsigned int *outlen);
#endif
