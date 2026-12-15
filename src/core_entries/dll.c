#include "Windows.h"
#include "driver.h"
#include "lib/hooks.h"

static DWORD WINAPI veles_thread(LPVOID context) { return (DWORD)veles_run(); }

static void start_veles(void) {
    HANDLE hThread = CreateThread(NULL, 0, veles_thread, NULL, 0, NULL);
    if (hThread == NULL) return;
    NtWaitForSingleObject(hThread, 0, NULL);
    CloseHandle(hThread);
}

__declspec(dllexport) void init(void) { start_veles(); }

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD fdwReason, LPVOID lpvReserved) {
    if (fdwReason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hinstDLL);
        CreateThread(NULL, 0, veles_thread, NULL, 0, NULL);
    }
    return TRUE;
}
