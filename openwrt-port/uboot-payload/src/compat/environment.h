#ifndef COMPAT_ENVIRONMENT_H
#define COMPAT_ENVIRONMENT_H
/* u-boot-2016 include/environment.h 最小等价物（Beceem 环境体系 shim 用）。
 * env_t/ENV_SIZE 与 U7 env 分区对齐：0x40000=4(crc)+0x3FFFC(data)。
 * env_export/env_import/saveenv/getenv_default/crc32 由 compat_env.c 提供。 */
#include <common.h>

#ifndef ENV_SIZE
#define ENV_SIZE 0x3FFFC
#endif

typedef struct env_s {
    unsigned int crc;               /* crc32(0, data, ENV_SIZE) */
    unsigned char data[ENV_SIZE];
} env_t;

int env_export(env_t *env);
int ubkk_env_restore(const void *buf, unsigned int size);
int ubkk_env_writable(void);
int saveenv(void);
char *getenv_default(const char *name);
unsigned int crc32(unsigned int crc, const void *buf, unsigned int len);

#endif
