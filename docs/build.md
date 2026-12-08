# Build and verify VBE

The evaluated native host was x86-64 Ubuntu 22.04.5 LTS under WSL2. The build used the distribution LLVM and Clang 14.0.0 packages and CMake 3.22.1. CMake 3.20 is the minimum configured in the source. Build the plugin against LLVM 14 from the same installation as the Clang and opt executables. The evaluated IR uses LLVM 14 typed pointers.

On Ubuntu 22.04, install the development packages:

```sh
sudo apt-get install build-essential cmake llvm-14 llvm-14-dev llvm-14-tools \
    clang-14 python3 binutils
```

From the source directory, build a Release plugin against the LLVM CMake configuration and record installed tool versions and the resulting hash:

```sh
llvm-config-14 --version
clang-14 --version
cmake --version
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLLVM_DIR="$(llvm-config-14 --cmakedir)"
cmake --build build --parallel
plugin="$PWD/build/VBE.so"
sha256sum "$plugin"
```

Check a distributed experiment binary against the digest for its revision in the reproduction package. A locally rebuilt plugin may have a different digest when the toolchain, CMake configuration or build inputs differ. The public tests check a local build's behavior.

```sh
for opt in -O0 -O1 -O2 -O3; do
    python3 tests/public/run.py "$plugin" --opt-level="$opt" || exit
done
VBE_REGIONS=/dev/null opt-14 -load-pass-plugin "$plugin" -passes=vbe \
    -verify-each -S tests/public/memcpy_alignment.ll \
    | FileCheck-14 tests/public/memcpy_alignment.ll
python3 examples/telemetry/run.py "$plugin"
```

The repository's [LLVM 14 workflow](../.github/workflows/llvm14.yml) invokes `bash tools/check_public.sh`, which includes the commands above and checks the telemetry region symbols across all three modules. The [reproduction guide](reproduction.md) lists the expected outputs and benchmark commands.

The packed-record benchmark compares the generated code and process CPU time against explicit conversions. Run `python3 tests/public/benchmark.py "$plugin" --opt-level=-O3`. See the [telemetry example](../examples/telemetry/README.md) for reproducible replay and other measurements.

## Optional big-endian reference

The evaluated reference uses an AArch64 big-endian musl GCC toolchain (GCC 11.2.1) and the `qemu-aarch64_be` user-mode interpreter (QEMU 7.2.0). Obtain an `aarch64_be-linux-musl-cross` build from the [musl.cc toolchain release assets](https://github.com/musl-cc/musl.cc/releases), or follow [musl-cross-make](https://github.com/richfelker/musl-cross-make) with `TARGET=aarch64_be-linux-musl`. Choose an archive for the host and record the actual executable versions. The Ubuntu [qemu-user](https://packages.ubuntu.com/jammy/qemu-user) and [qemu-user-static](https://packages.ubuntu.com/jammy/qemu-user-static) packages provide the corresponding interpreters, with versions that depend on the distribution. The telemetry reference is linked statically and runs without a guest root filesystem.

```sh
python3 examples/telemetry/run.py "$plugin" --opt-level=-O3 \
    --cross-cc /path/to/aarch64_be-linux-musl-gcc \
    --qemu /path/to/qemu-aarch64_be
```

Use the actual path to `qemu-aarch64_be-static` for a statically linked interpreter. For native coverage, the runner additionally requires matching `llvm-profdata-14`, `llvm-cov-14` and the Clang 14 profiling runtime, typically supplied by `libclang-rt-14-dev` on Ubuntu.
