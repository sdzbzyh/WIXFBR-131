/* shim.h — payload → 厂商 U-Boot 直通层（MIPS32 BE，同地址空间调用） */
#ifndef UBKK_SHIM_H
#define UBKK_SHIM_H
#include <stdint.h>
#include <stdarg.h>
#include "va_table.h"

typedef int (*fn_printf)(const char *fmt, ...);
typedef int (*fn_vsprintf)(char *buf, const char *fmt, va_list ap);

/* 证据A 直通 */
static inline int ub_printf(const char *fmt, ...) {
    va_list ap; char buf[512];
    va_start(ap, fmt);
    ((fn_vsprintf)VA_vsprintf)(buf, fmt, ap);
    va_end(ap);
    return ((fn_printf)VA_printf)("%s", buf);
}
#endif
