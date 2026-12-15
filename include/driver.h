#pragma once

#include "loader_types.h"

// Creates and owns an Instance for the duration of the run.
int veles_run(void);

// Borrows a caller-owned Instance. The caller retains ownership if this returns.
int veles_run_with_instance(IN PInstance instance);

// Reports whether an Instance is currently claimed by a Veles run in this process.
BOOL veles_instance_exists(void);
