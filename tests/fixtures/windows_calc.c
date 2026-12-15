/*
 * Manual argument-forwarding and PE-relocation verification fixture.
 *
 * Build with:
 *   x86_64-w64-mingw32-gcc -std=c11 -Wall -Wextra -Werror -O2 \
 *     tests/fixtures/windows_calc.c -o /tmp/windows_calc.exe
 */
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>

static int parse_integer(const char **cursor, long *value) {
    char *end = NULL;
    errno = 0;
    long parsed = strtol(*cursor, &end, 10);
    if (end == *cursor || errno == ERANGE) return 0;
    *cursor = end;
    *value = parsed;
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s INTEGER[+-*/]INTEGER\n", argv[0]);
        return 2;
    }

    const char *cursor = argv[1];
    long left = 0;
    long right = 0;
    if (!parse_integer(&cursor, &left)) {
        fprintf(stderr, "invalid expression: %s\n", argv[1]);
        return 3;
    }

    char operation = *cursor++;
    if (!parse_integer(&cursor, &right) || *cursor != '\0') {
        fprintf(stderr, "invalid expression: %s\n", argv[1]);
        return 3;
    }

    long result = 0;
    switch (operation) {
        case '+':
            result = left + right;
            break;
        case '-':
            result = left - right;
            break;
        case '*':
            result = left * right;
            break;
        case '/':
            if (right == 0) {
                fprintf(stderr, "division by zero\n");
                return 4;
            }
            result = left / right;
            break;
        default:
            fprintf(stderr, "unsupported operator: %c\n", operation);
            return 3;
    }

    printf("%ld\n", result);
    return 0;
}
