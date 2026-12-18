#ifndef COMPAT_DIV64_H
#define COMPAT_DIV64_H
#include <common.h>
#define do_div(n, base) ({ u32 __rem = (u32)((n) % (base)); (n) /= (base); __rem; })
#endif
