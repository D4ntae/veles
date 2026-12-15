cmake_minimum_required(VERSION 3.20)
project(CodeObfuscation)

find_package(LLVM REQUIRED CONFIG)

message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")
message(STATUS "Using LLVMConfig.cmake in: ${LLVM_DIR}")

list(APPEND CMAKE_MODULE_PATH "${LLVM_CMAKE_DIR}")
include(AddLLVM)

add_definitions(${LLVM_DEFINITIONS})
execute_process(
    COMMAND llvm-config --includedir
    OUTPUT_VARIABLE LLVM_INCLUDE_DIR
    OUTPUT_STRIP_TRAILING_WHITESPACE
)
include_directories(${LLVM_INCLUDE_DIR})

add_library(InstructionSubstitution SHARED Substitution.cpp)
set_target_properties(InstructionSubstitution PROPERTIES PREFIX "" OUTPUT_NAME "instruction_substitution")
target_link_libraries(InstructionSubstitution PRIVATE LLVM)

add_library(BogusCF SHARED BogusCF.cpp)
set_target_properties(BogusCF PROPERTIES PREFIX "" OUTPUT_NAME "bogus_cf")
target_link_libraries(BogusCF PRIVATE LLVM)

add_library(CFF SHARED CFF.cpp)
set_target_properties(CFF PROPERTIES PREFIX "" OUTPUT_NAME "cff")
target_link_libraries(CFF PRIVATE LLVM)

add_library(DeadCode SHARED DeadCode.cpp)
set_target_properties(DeadCode PROPERTIES PREFIX "" OUTPUT_NAME "dead_code")
target_link_libraries(DeadCode PRIVATE LLVM)

if(APPLE)
    target_link_options(InstructionSubstitution PRIVATE -undefined dynamic_lookup)
    target_link_options(BogusCF PRIVATE -undefined dynamic_lookup)
    target_link_options(CFF PRIVATE -undefined dynamic_lookup)
endif()
