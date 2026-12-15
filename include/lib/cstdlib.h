#pragma once

#include <windows.h>

void *mem_set(void *dst, int c, SIZE_T n);
void *mem_cpy(void *dst, const void *src, SIZE_T n);
WCHAR *wstr_cat(WCHAR *dst, const WCHAR *first, const WCHAR *second);
SIZE_T str_len(const char *s);
int str_cmp(const char *a, const char *b);
int wstr_cmp(const WCHAR *a, const WCHAR *b);
int str_icmp(const char *a, const char *b);
