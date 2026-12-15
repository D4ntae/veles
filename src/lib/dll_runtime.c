#include "lib/dll_runtime.h"
#include "driver.h"

static BOOL veles_started = FALSE;

static DWORD WINAPI veles_worker(LPVOID argument) { return (DWORD)veles_run(); }

BOOL veles_start_once_async(void) {
    HANDLE thread;

    if (veles_started) return TRUE;

    veles_started = TRUE;
    thread = CreateThread(NULL, 0, veles_worker, NULL, 0, NULL);
    if (thread == NULL) {
        veles_started = FALSE;
        return FALSE;
    }

    CloseHandle(thread);
    return TRUE;
}
