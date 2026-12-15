#!/bin/bash
set -e
cd "$(dirname "$0")"
mkdir -p build
cd build
rm -rf ./*
cmake .. -DLLVM_DIR=$(llvm-config --cmakedir)
make
cp instruction_substitution.so bogus_cf.so cff.so dead_code.so ../../../llvm-passes/
echo "Copied passes to llvm-passes/"
