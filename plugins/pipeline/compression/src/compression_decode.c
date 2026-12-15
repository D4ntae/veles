#include "Windows.h"
#include "pipeline/compression.h"
#include "config.h"
#include "lib/cstdlib.h"
#include "lib/hooks.h"
#include "lib/log.h"

/* Named constants for the COMPRESSION enum projected from build configuration. */
#define COMPRESSION_LZ4 0
#define COMPRESSION_STORE 1

#if COMPRESSION == COMPRESSION_LZ4

/* Byte-wise LZ4 block decoder (https://lz4.github.io/lz4/). Every read is
 * bounds-checked and every copy stays inside the allocation the caller sized
 * from the artifact header, so a corrupt body is rejected instead of
 * overrunning memory. Overlapping matches are reproduced with a forward
 * byte-by-byte copy, which also handles run-length style offsets. */
static Result lz4_decode(const BYTE *input, SIZE_T input_len, PBYTE output, SIZE_T output_len) {
    const BYTE *ip = input;
    const BYTE *ip_end = input + input_len;
    PBYTE op = output;
    const BYTE *op_end = output + output_len;

    while (ip < ip_end) {
        const BYTE token = *ip++;
        SIZE_T literal_len = (SIZE_T)(token >> 4);
        if (literal_len == 15) {
            while (ip < ip_end && *ip == 255) {
                literal_len += 255;
                ip++;
            }
            if (ip >= ip_end) return RESULT_APP("truncated lz4 literal length");
            literal_len += *ip++;
        }
        if ((SIZE_T)(ip_end - ip) < literal_len || (SIZE_T)(op_end - op) < literal_len) {
            return RESULT_APP("corrupt lz4 literal run");
        }
        for (SIZE_T i = 0; i < literal_len; i++) *op++ = *ip++;
        if (ip == ip_end) break;

        if (ip_end - ip < 2) return RESULT_APP("truncated lz4 match offset");
        const WORD offset = (WORD)(ip[0] | (WORD)(ip[1] << 8));
        ip += 2;
        if (offset == 0 || (SIZE_T)offset > (SIZE_T)(op - output)) {
            return RESULT_APP("invalid lz4 match offset");
        }

        SIZE_T match_len = (SIZE_T)(token & 15) + 4;
        if ((token & 15) == 15) {
            while (ip < ip_end && *ip == 255) {
                match_len += 255;
                ip++;
            }
            if (ip >= ip_end) return RESULT_APP("truncated lz4 match length");
            match_len += *ip++;
        }
        if ((SIZE_T)(op_end - op) < match_len) {
            return RESULT_APP("corrupt lz4 match length");
        }
        for (SIZE_T i = 0; i < match_len; i++) {
            *op = *(op - offset);
            op++;
        }
    }

    if (op != op_end) return RESULT_APP("decompressed size does not match the artifact header");
    return RESULT_OK;
}
#endif

Result decode_compression(IN PInstance inst, IN PBYTE input, IN SIZE_T input_len, OUT PBYTE *output, OUT SIZE_T *output_len) {
    (void)inst;
    if (input == NULL || output == NULL || output_len == NULL) {
        return RESULT_APP("invalid compression decode parameters");
    }
    if (input_len < COMPRESSION_HEADER_SIZE) {
        return RESULT_APP("compressed payload is missing its size header");
    }

    unsigned long long original = 0;
    unsigned long long encodedBodySize = 0;
    for (int i = 0; i < 8; i++) {
        original |= (unsigned long long)input[i] << (i * 8);
        encodedBodySize |= (unsigned long long)input[i + 8] << (i * 8);
    }
    if (original > COMPRESSION_MAX_DECOMPRESSED_SIZE) {
        return RESULT_APP("declared payload size exceeds the supported limit");
    }

    SIZE_T availableBodySize = input_len - COMPRESSION_HEADER_SIZE;
    if (encodedBodySize > availableBodySize) {
        return RESULT_APP("compressed payload body is truncated");
    }
    SIZE_T body_len = (SIZE_T)encodedBodySize;
    if (body_len != availableBodySize) {
        return RESULT_APP("compressed payload has trailing data");
    }

    const BYTE *body = input + COMPRESSION_HEADER_SIZE;

    /* Always backed by a heap allocation; the decode pipeline frees stage
     * outputs with HeapFree. A one-byte allocation keeps a zero-length
     * payload representable as a non-NULL stage output. */
    PBYTE buffer = HeapAlloc(GetProcessHeap(), 0, original == 0 ? 1 : (SIZE_T)original);
    if (buffer == NULL) {
        return RESULT_APP("failed to allocate the decompressed payload buffer");
    }

    Result result;
#if COMPRESSION == COMPRESSION_STORE
    if (body_len != original) {
        result = RESULT_APP("stored payload length does not match its size header");
    } else {
        if (original != 0) mem_cpy(buffer, body, body_len);
        result = RESULT_OK;
    }
#else
    result = lz4_decode(body, body_len, buffer, (SIZE_T)original);
#endif
    if (RESULT_FAILED(result)) {
        HeapFree(GetProcessHeap(), 0, buffer);
        return result;
    }

    *output = buffer;
    *output_len = (SIZE_T)original;

    DSUCC("decode_compression: restored %I64u bytes", original);
    return RESULT_OK;
}
