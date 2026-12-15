/*
 * PE loading niceties ported from the main loader's PE processor
 * (plugins/processor/pe). Used by the loader's go() in loader.c.
 */

#pragma once

#include "tcg.h"

/* validate the appended blob looks like a mappable PE image */
BOOL ValidateImage(char *src);

/* reserve/commit the image RW, preferring the image's preferred base */
char *AllocateImage(DLLDATA *data);

/* apply least-permissive per-section memory protections */
void SetSectionPermissions(DLLDATA *data, char *dst);

/* run TLS callbacks with DLL_PROCESS_ATTACH, if the image has any */
void RunTlsCallbacks(DLLDATA *data, char *dst);

/* zero the mapped PE headers */
void EraseHeaders(DLLDATA *data, char *dst);
