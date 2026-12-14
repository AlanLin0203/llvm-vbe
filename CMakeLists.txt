cmake_minimum_required(VERSION 3.20)
project(vbe_pass LANGUAGES CXX C)

if(NOT LLVM_DIR)
  message(FATAL_ERROR "请设置 -DLLVM_DIR=<llvm cmake 目录>，例如 $(llvm-config --cmakedir)")
endif()

find_package(LLVM REQUIRED CONFIG)
message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")

# LLVM's CMake helpers (AddLLVM.cmake) live in LLVM_CMAKE_DIR; make findable.
list(APPEND CMAKE_MODULE_PATH "${LLVM_CMAKE_DIR}")
include(AddLLVM)

# 兜底：若某些测试 .c 与插件源码同目录，LLVM 14 的 llvm_check_source_file_list
# 会把它们当作“未知源文件”。这里显式放行，避免顶层残留 .c 触发报错。
set(LLVM_OPTIONAL_SOURCES demo_vbe_semantics.c region_file.c)

# 编译为可加载的 opt 插件（Linux/macOS 下是 libVBE.so，Windows 下是 VBE.dll）。
add_llvm_pass_plugin(VBE VBE.cpp)
target_include_directories(VBE SYSTEM PRIVATE ${LLVM_INCLUDE_DIRS})
