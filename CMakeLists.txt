cmake_minimum_required(VERSION 3.20)
project(vbe_pass LANGUAGES CXX C)

if(NOT LLVM_DIR)
  message(FATAL_ERROR "Set LLVM_DIR with -DLLVM_DIR=$(llvm-config-14 --cmakedir)")
endif()

find_package(LLVM REQUIRED CONFIG)
message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")

# LLVM's CMake helpers (AddLLVM.cmake) live in LLVM_CMAKE_DIR; make findable.
list(APPEND CMAKE_MODULE_PATH "${LLVM_CMAKE_DIR}")
include(AddLLVM)

add_llvm_pass_plugin(VBE src/VBE.cpp)
target_include_directories(VBE SYSTEM PRIVATE ${LLVM_INCLUDE_DIRS})
