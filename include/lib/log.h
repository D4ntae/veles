#pragma once

#include "lib/result.h"

#ifdef _DEBUG
#include <windows.h>

#define DEBUG_LOG(prefix, ...)                                            \
    do {                                                                  \
        CHAR debug_location_[1024];                                       \
        CHAR debug_message_[1024];                                        \
        wsprintfA(debug_location_, prefix "%s:%d] ", __FILE__, __LINE__); \
        wsprintfA(debug_message_, __VA_ARGS__);                           \
        OutputDebugStringA(debug_location_);                              \
        OutputDebugStringA(debug_message_);                               \
        OutputDebugStringA("\n");                                         \
    } while (0)

#define DINFO(...) DEBUG_LOG("[*] [", __VA_ARGS__)
#define DWARN(...) DEBUG_LOG("[?] [", __VA_ARGS__)
#define DERR(...) DEBUG_LOG("[!] [", __VA_ARGS__)
#define DSUCC(...) DEBUG_LOG("[+] [", __VA_ARGS__)
#else
#define DINFO(...) \
    do {           \
    } while (0)
#define DWARN(...) \
    do {           \
    } while (0)
#define DERR(...) \
    do {          \
    } while (0)
#define DSUCC(...) \
    do {           \
    } while (0)
#endif

// Debug-only formatted output for a Result value. No-op in release builds.
#ifdef _DEBUG
#define DLOG_RESULT(result, label)                                                                                                                                  \
    do {                                                                                                                                                            \
        Result dlog_result_ = (result);                                                                                                                             \
        switch (dlog_result_.category) {                                                                                                                            \
            case STATUS_WINAPI:                                                                                                                                     \
                DERR("%s: %s failed with win32 error 0x%08lX", (label), dlog_result_.message ? dlog_result_.message : "unknown Win32 function", dlog_result_.code); \
                break;                                                                                                                                              \
            case STATUS_NTAPI:                                                                                                                                      \
                if (dlog_result_.message)                                                                                                                           \
                    DERR("%s: %s failed with nt error 0x%08lX", (label), dlog_result_.message, dlog_result_.code);                                                  \
                else                                                                                                                                                \
                    DERR("%s: nt error 0x%08lX", (label), dlog_result_.code);                                                                                       \
                break;                                                                                                                                              \
            case STATUS_APP:                                                                                                                                        \
                DERR("%s: %s", (label), dlog_result_.message ? dlog_result_.message : "application error");                                                         \
                break;                                                                                                                                              \
            default:                                                                                                                                                \
                break;                                                                                                                                              \
        }                                                                                                                                                           \
    } while (0)
#else
#define DLOG_RESULT(result, label) \
    do {                           \
    } while (0)
#endif
