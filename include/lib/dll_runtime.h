#pragma once

#include "Windows.h"

// Starts veles_run on at most one worker thread. Call this from an exported
// function, not from DllMain while the Windows loader lock is held.
BOOL veles_start_once_async(void);
