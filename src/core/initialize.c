#include "Windows.h"
#include "initialize.h"
#include "config.h"

Result initialize(PInstance inst) {
    if (!inst) return RESULT_APP("invalid instance");

    return RESULT_OK;
}
