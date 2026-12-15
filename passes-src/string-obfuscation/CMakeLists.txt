cmake_minimum_required(VERSION 3.20)
project(StringObfuscation)

find_package(LLVM REQUIRED CONFIG)

message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")
message(STATUS "Using LLVMConfig.cmake in: ${LLVM_DIR}")

list(APPEND CMAKE_MODULE_PATH "${LLVM_CMAKE_DIR}")
include(AddLLVM)

add_definitions(${LLVM_DEFINITIONS})

add_library(StringObfuscation SHARED StringObfuscation.cpp)
target_include_directories(StringObfuscation PRIVATE ${LLVM_INCLUDE_DIRS})

set_target_properties(StringObfuscation PROPERTIES PREFIX "" OUTPUT_NAME "string_obfuscation")

target_link_libraries(StringObfuscation PRIVATE LLVM)

# Suppress undefined symbol warnings on Linux (LLVM symbols come from opt)
if(APPLE)
    target_link_options(StringObfuscation PRIVATE -undefined dynamic_lookup)
endif()
