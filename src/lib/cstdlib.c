#include <windows.h>
#include "lib/cstdlib.h"

void *mem_set(void *dst, int c, SIZE_T n) {
    unsigned char *p = (unsigned char *)dst;
    while (n--) *p++ = (unsigned char)c;
    return dst;
}

void *mem_cpy(void *dst, const void *src, SIZE_T n) {
    unsigned char *d = (unsigned char *)dst;
    const unsigned char *s = (const unsigned char *)src;
    while (n--) *d++ = *s++;
    return dst;
}

WCHAR *wstr_cat(WCHAR *dst, const WCHAR *first, const WCHAR *second) {
    WCHAR *out = dst;

    while (*first) *out++ = *first++;
    while (*second) *out++ = *second++;
    *out = L'\0';

    return dst;
}

SIZE_T str_len(const char *s) {
    SIZE_T n = 0;
    while (*s++) n++;
    return n;
}

int str_cmp(const char *a, const char *b) {
    while (*a && *a == *b) {
        a++;
        b++;
    }
    return (unsigned char)*a - (unsigned char)*b;
}

int wstr_cmp(const WCHAR *a, const WCHAR *b) {
    while (*a && *a == *b) {
        a++;
        b++;
    }
    return (int)*a - (int)*b;
}

int str_icmp(const char *a, const char *b) {
    unsigned char ca, cb;
    do {
        ca = (unsigned char)*a++;
        cb = (unsigned char)*b++;
        if (ca >= 'A' && ca <= 'Z') ca += 32;
        if (cb >= 'A' && cb <= 'Z') cb += 32;
    } while (ca && ca == cb);
    return ca - cb;
}
