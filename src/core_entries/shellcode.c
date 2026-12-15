#include "Windows.h"
#include "driver.h"

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved) {
    if (reason == DLL_PROCESS_ATTACH) {
        /*
         * The PIC loader calls DllMain directly and returns when DllMain does.
         * Running Veles on a detached thread lets the shellcode invocation
         * report completion while that thread still executes from the
         * reflectively mapped image. Runners commonly tear down their host or
         * execution context as soon as the shellcode entry point returns.
         *
         * This is the shellcode-only entry point, so keep the invocation alive
         * for the lifetime of Veles instead of using normal asynchronous DLL
         * startup semantics.
         */
        veles_run();
    }
    return TRUE;
}
