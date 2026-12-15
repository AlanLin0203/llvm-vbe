# VBE

Virtual Big-Endian (VBE) is an LLVM pass plugin for compiling selected big-endian C storage into native little-endian programs. It is intended for host-side tests of source-available software and protocol code. The application must already be buildable for the host, including any needed adaptations to device interfaces or data layouts.

Version 1.0.3 diagnoses a dependent access when a loaded pointer cannot be traced to one local slot. This includes [global pointers and selected slots](tests/public/pointer_containers.py). Strict builds reject such accesses. Warning builds retain the pointer-storage heuristic and can return an incorrect value. See the [diagnostic matrix](docs/usage.md#diagnostic-matrix) before using the plugin in a new port.

Version 1.0.2 warns when an address trace needs more than 12 edges. Strict builds reject the affected access. See the [depth checks](tests/public/trace_depth.py) before relying on the configured default for indirect accesses.

Version 1.0.1 diagnoses unresolved reloads from recognized local pointer slots, including unresolved alternatives at joins. It also tracks packed fields and type exceptions through combined array and field indices. The [regression suite](tests/public/origins.py) checks both changes.

## Documentation

- [Plugin source](src/VBE.cpp) and [CMake build target](CMakeLists.txt)
- [Build guide](docs/build.md) for LLVM 14 setup, version checks and the test suite
- [Usage and CLI](docs/usage.md) for Clang, `opt`, diagnostics and transformation reports
- [Region file reference](docs/regions.md) for grammar, precedence and conflict handling
- [Telemetry example](examples/telemetry/README.md) for the public byte-level replay, optional big-endian reference, coverage and performance runs
- [CCSDS primary-header example](examples/ccsds/README.md) for public protocol fixtures and native instrumentation
- [Volatile field experiment](examples/volatile_field/README.md) for a complete 16-bit byte check
- [Public measurements](measurements/) and [independent summary check](tools/check_measurements.py)
- [Reproduction guide](docs/reproduction.md) for the expected test output, benchmark commands and public evidence map

## Quick start

On x86-64 Ubuntu 22.04, install CMake, a C++ toolchain, `llvm-14-dev`, `llvm-14`, `clang-14`, `llvm-14-tools` and Python 3. From the repository root:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLLVM_DIR="$(llvm-config-14 --cmakedir)"
cmake --build build --parallel
python3 examples/telemetry/run.py "$PWD/build/VBE.so"
```

The telemetry example checks 110 replies against a Python oracle at each optimization level from `-O0` to `-O3`. For an existing application, start with `default little` and mark the wire regions. Recompile affected translation units after changing the rules. The [CI setup](docs/usage.md#ci-checks) shows how to combine rule validation, symbol checks, a strict build and byte-level tests.

## Supported and unsupported constructs

| Construct | Scope |
| --- | --- |
| Scalar loads and stores | Supports `i16`, `i32`, `i64`, `float` and `double`. Byte-sized accesses require no swap. |
| Static initializers | Encodes eligible writable scalars and homogeneous arrays of supported scalars, and eligible read-only scalars selected explicitly. Byte arrays can hold an existing byte representation. Unsupported selected nonzero initializers are diagnosed. |
| Fixed-length `llvm.memcpy` between orders | Requires equal scalar element types and a provably homogeneous range of whole elements on both ends, with at most 65,536 elements. |
| Copies within one order | Leaves `llvm.memcpy` unchanged when source and destination are classified in the same order. No byte swaps are inserted. |
| General raw copies or uninitialized representation bytes | Copy already-encoded bytes between regions classified in the same storage order. An ambiguous cross-order copy produces a diagnostic and fails a strict build. |
| Bitfields, general union or aggregate layouts, vectors | Representation changes are outside the supported contract. A packed scalar field is a distinct case and can contribute byte-order evidence. |
| Volatile or atomic accesses, MMIO | Detected selected volatile or atomic accesses remain unchanged and produce a diagnostic. Other MMIO may be indistinguishable from ordinary memory in IR. Isolate device and synchronization operations. |
| `memmove`, `memset`, inline assembly | Byte-order behavior is outside the supported contract. |
| General interprocedural aliasing, LTO | The pass uses bounded local tracing. Keep LTO disabled for evaluated use. |

## Supported toolchains and maintenance

| Toolchain | Status |
| --- | --- |
| LLVM and Clang 14, typed pointers, x86-64 Linux | Currently supported. The test workflow uses Ubuntu 22.04 and exercises Clang and `opt` at the public coverage levels. |
| LLVM and Clang 15–16 | Untested. These versions default to opaque pointers. |
| LLVM and Clang 17 and later | Unsupported. An opaque-pointer port must derive element types from IR operations, allocations and declarations. |

The [LLVM pointer migration guide](https://llvm.org/docs/OpaquePointers.html) describes how to obtain types from individual operations. For VBE, a migration must recover the scalar type for each supported copy, diagnose unresolved copies and pass the byte oracle, alignment and rule tests before adding a supported LLVM version.

The [CI workflow](.github/workflows/llvm14.yml) builds and runs public LLVM 14 checks. To run the same checks locally, use `bash tools/check_public.sh` from the source directory after installing the prerequisites. The optional QEMU reference and timing experiments can be run separately.

Use the [issue tracker](https://github.com/AlanLin0203/llvm-vbe/issues) for compiler compatibility and reproducibility reports. Include the tool versions, optimization level, a minimal public fixture and any relevant report rows. For code changes, include a test if the change affects conversion or diagnostic behavior. Release snapshots should identify the exact Git revision, tested toolchain and artifact checksums. Keep a prior snapshot available when a tested artifact depends on it.

## License

Apache-2.0 WITH LLVM-exception. See [LICENSE.txt](LICENSE.txt).
