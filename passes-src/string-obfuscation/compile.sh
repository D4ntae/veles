#!/bin/bash
set -e
cd "$(dirname "$0")"

LLVM_CONFIG="${LLVM_CONFIG:-$(command -v llvm-config-22 || command -v llvm-config)}"
if [[ -z "$LLVM_CONFIG" ]]; then
    echo "llvm-config was not found" >&2
    exit 1
fi

mkdir -p build
cd build
rm -rf ./*
cmake .. -DLLVM_DIR="$($LLVM_CONFIG --cmakedir)"
make
cp string_obfuscation.so ../../../llvm-passes/
echo "Built with $($LLVM_CONFIG --version) and copied to llvm-passes/"
