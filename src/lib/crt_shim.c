// Release artifacts are linked without the CRT. LLVM transformations may emit
// an atexit reference for generated cleanup registration; release builds have
// no process teardown path, so keep the compatibility shim isolated here.
#ifndef _DEBUG
typedef unsigned long long veles_size_t;

veles_size_t wcslen(const unsigned short *string) {
    veles_size_t length = 0;
    while (*string++) length++;
    return length;
}

int atexit(void (*function)(void)) {
    (void)function;
    return 0;
}
#endif
