#include "Windows.h"
#include "lib/log.h"
#include "loader_types.h"

Result execute_impl(IN PInstance inst, IN PVOID entry_point) {
    DINFO("Creating thread at 0x%p", entry_point);

    HANDLE thread = CreateThread(NULL, 0, (LPTHREAD_START_ROUTINE)entry_point, NULL, 0, NULL);
    if (!thread) {
        return RESULT_WINAPI("CreateThread");
    }

    DSUCC("Thread created, waiting for execution to complete");
    WaitForSingleObject(thread, INFINITE);

    DWORD exit_code;
    GetExitCodeThread(thread, &exit_code);
    DINFO("Thread exited with code: %lu", exit_code);
    CloseHandle(thread);

    return RESULT_OK;
}
