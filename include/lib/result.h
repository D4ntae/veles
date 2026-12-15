#pragma once

#include <stddef.h>

// Stable result contract shared by core stages, libraries, and plugins.
// Messages are borrowed static strings (an application error description or
// a failed Win32/NT function name); callers must not free them.
typedef struct {
    unsigned char category;
    unsigned long code;
    const char *message;
} Result;

#define STATUS_OK 0      // success
#define STATUS_WINAPI 1  // Win32 call failed; code is a Win32 error
#define STATUS_NTAPI 2   // NT syscall failed; code is an NTSTATUS
#define STATUS_APP 3     // application failure; message describes the error

// Diagnostic strings are removed by preprocessing in release builds while the
// result category and error code remain available to control flow.
#ifdef _DEBUG
#define RESULT_DEBUG_MESSAGE(text) (text)
#else
#define RESULT_DEBUG_MESSAGE(text) NULL
#endif

// Pass only the failed function name to capture GetLastError() immediately, or
// pass an error code first when it had to be preserved across cleanup.
#define RESULT_WINAPI_AUTO(function) ((Result){STATUS_WINAPI, (unsigned long)GetLastError(), RESULT_DEBUG_MESSAGE(function)})
#define RESULT_WINAPI_CODE(error, function) ((Result){STATUS_WINAPI, (unsigned long)(error), RESULT_DEBUG_MESSAGE(function)})
#define RESULT_WINAPI_SELECT(_1, _2, constructor, ...) constructor
#define RESULT_WINAPI(...) RESULT_WINAPI_SELECT(__VA_ARGS__, RESULT_WINAPI_CODE, RESULT_WINAPI_AUTO)(__VA_ARGS__)

// An NTSTATUS is always explicit. An optional function name identifies the
// failing native API call in diagnostics.
#define RESULT_NTAPI_CODE(status) ((Result){STATUS_NTAPI, (unsigned long)(status), NULL})
#define RESULT_NTAPI_FUNCTION(status, function) ((Result){STATUS_NTAPI, (unsigned long)(status), RESULT_DEBUG_MESSAGE(function)})
#define RESULT_NTAPI_SELECT(_1, _2, constructor, ...) constructor
#define RESULT_NTAPI(...) RESULT_NTAPI_SELECT(__VA_ARGS__, RESULT_NTAPI_FUNCTION, RESULT_NTAPI_CODE)(__VA_ARGS__)

#define RESULT_OK ((Result){STATUS_OK, 0, NULL})
#define RESULT_APP(text) ((Result){STATUS_APP, 0, RESULT_DEBUG_MESSAGE(text)})

#define RESULT_FAILED(result) ((result).category != STATUS_OK)

static inline int result_is_ok(Result result) { return result.category == STATUS_OK; }
static inline int result_is_error(Result result) { return result.category == STATUS_WINAPI || result.category == STATUS_NTAPI || result.category == STATUS_APP; }
