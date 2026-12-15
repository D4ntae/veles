#include <windows.h>

#include "lib/hashing.h"

unsigned long long djb2A(const char *str) {
    if (str == NULL) return 0;

    unsigned long long hash = 0x1337;
    int c;
    while ((c = *str++)) hash = ((hash << 5) + hash) + (c >= 'A' && c <= 'Z' ? c + 32 : c);
    return hash;
}

unsigned long long djb2W(const WCHAR *str) {
    if (str == NULL) return 0;

    unsigned long long hash = 0x1337;
    WCHAR c;
    while ((c = *str++)) hash = ((hash << 5) + hash) + (c >= L'A' && c <= L'Z' ? c + 32 : c);
    return hash;
}
