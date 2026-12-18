/* mini_libc.c — payload 自带最小 libc（不链接宿主 libc）
 * memcpy/memset/strlen/strcmp 等自带实现，避免依赖 VA 表未完成项；
 * VA 表就绪后可切换为直通（性能）但保留自带版兜底。 */
#include <stddef.h>

void *memcpy(void *d, const void *s, size_t n) {
    unsigned char *D = d; const unsigned char *S = s;
    while (n--) *D++ = *S++;
    return d;
}
void *memset(void *d, int c, size_t n) {
    unsigned char *D = d;
    while (n--) *D++ = (unsigned char)c;
    return d;
}
size_t strlen(const char *s) {
    const char *p = s; while (*p) p++; return (size_t)(p - s);
}
int strcmp(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return (unsigned char)*a - (unsigned char)*b;
}
int strncmp(const char *a, const char *b, size_t n) {
    while (n && *a && *a == *b) { a++; b++; n--; }
    return n ? (unsigned char)*a - (unsigned char)*b : 0;
}
char *strcpy(char *d, const char *s) {
    char *r = d; while ((*d++ = *s++)); return r;
}
