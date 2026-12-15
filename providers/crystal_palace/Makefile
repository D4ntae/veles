# Crystal Palace PIC loader object build.
# This Makefile only builds MinGW COFF objects. The top-level Makefile invokes cpl.

ROOT      ?= ../..
BUILD_DIR ?= $(ROOT)/cache/pic
OUT       ?= $(BUILD_DIR)/loader.x64.o
ARCH      ?= x64

PIC_CC    ?= x86_64-w64-mingw32-gcc
PIC_LD    ?= x86_64-w64-mingw32-ld
# Top-level tool variables are command-line make variables and propagate through
# MAKEFLAGS. Override them here so the PIC helper always uses the MinGW tools.
override CC := $(PIC_CC)
override LD := $(PIC_LD)

SRC_DIR   := src
INC_DIR   := include
OBJ_DIR   := $(BUILD_DIR)/obj

C_SRCS    := $(wildcard $(SRC_DIR)/*.c)
C_OBJS    := $(patsubst $(SRC_DIR)/%.c,$(OBJ_DIR)/%.o,$(C_SRCS))

CFLAGS    := -std=gnu11 -Os -ffreestanding -fno-builtin
CFLAGS    += -ffunction-sections -fdata-sections -fno-asynchronous-unwind-tables
CFLAGS    += -fno-stack-protector -fno-ident -fno-exceptions
CFLAGS    += -Wall -Wextra -Wno-unused-parameter
CFLAGS    += -DWIN_X64 -D_WIN64 -I$(INC_DIR)

all: $(OUT)

$(OUT): $(C_OBJS)
	mkdir -p $(dir $@)
	# --strip-all drops the per-file COFF FILE symbols; cpl rejects duplicate
	# .file entries when more than one source is merged with ld -r.
	$(LD) -r --strip-all -o $@ $(C_OBJS)

$(OBJ_DIR)/%.o: $(SRC_DIR)/%.c
	mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c $< -o $@

clean:
	rm -f $(C_OBJS) $(OUT)
	@find $(BUILD_DIR) -mindepth 1 -type d -empty -delete 2>/dev/null; true

.PHONY: all clean
