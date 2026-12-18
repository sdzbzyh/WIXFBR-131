#ifndef COMPAT_IPQ_API_H
#define COMPAT_IPQ_API_H
#include <common.h>
/* Beceem 桩：webterm.c 引用的 Qualcomm API 面。mmc_host 仅声明不引用。 */
typedef struct { int unused; } qca_mmc;
void set_file_info_env(unsigned long addr, unsigned long size);
void print_size(unsigned long size, const char *suffix);
void json_escape(const char *in, char *out, unsigned long outlen);
#endif
