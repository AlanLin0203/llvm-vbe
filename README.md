# VBE

Virtual Big-Endian (VBE) is an LLVM pass plugin for compiling selected big-endian C storage into native little-endian programs. It is intended for host-side tests of source-available software and protocol code. The application must already be buildable for the host, including any needed adaptations to device interfaces or data layouts.

## Documentation

- [Build guide](docs/build.md) for LLVM 14 setup, version checks and the test suite
- [Usage and CLI](docs/usage.md) for Clang, `opt`, diagnostics and transformation reports
- [Region file reference](docs/regions.md) for grammar, precedence and conflict handling
- [Telemetry example](examples/telemetry/README.md) for the public byte-level replay, optional big-endian reference, coverage and performance runs

## Quick start

On x86-64 Ubuntu 22.04, install CMake, a C++ toolchain, `llvm-14-dev`, `llvm-14`, `clang-14`, `llvm-14-tools` and Python 3. From the repository root:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLLVM_DIR="$(llvm-config-14 --cmakedir)"
cmake --build build --parallel
python3 examples/telemetry/run.py "$PWD/build/VBE.so"
```

The telemetry example checks each protocol reply against a Python oracle. For an existing application, start with `default little` and explicitly mark the required wire regions. Recompile affected translation units after adjusting rules. In CI, build the application with `VBE_STRICT=1` to reject detected mixed-order origins, then run byte-level tests. Strict checking is limited to ambiguities within the pass's analysis.

## Supported and unsupported constructs

| Construct | Scope |
| --- | --- |
| Scalar loads and stores | Supports `i16`, `i32`, `i64`, `float` and `double`. Byte-sized accesses require no swap. |
| Static initializers | Encodes eligible writable scalar constants in big-endian regions. Aggregate and vector initializer encoding is unsupported. |
| Fixed-length `llvm.memcpy` between orders | Supports identifiable destination elements of a supported scalar type, possibly in an array. The length must be a whole number of elements, with at most 65,536 elements. |
| Copies within one order | Leaves `llvm.memcpy` unchanged when source and destination are classified in the same order. No byte swaps are inserted. |
| General raw copies or uninitialized representation bytes | Cross-order conversion of byte buffers, padding, arbitrary layouts or uninitialized data is unsupported. The pass can leave unsupported copies unchanged. |
| Bitfields, general union or aggregate layouts, vectors | Representation changes are outside the supported contract. A packed scalar field is a distinct case and can contribute byte-order evidence. |
| Volatile or atomic accesses, MMIO | Device and synchronization semantics are outside the supported contract. A scalar opcode can still be transformed if its address is classified as big endian. Keep these regions in host order or separate them from the converted code. |
| `memmove`, `memset`, inline assembly | Byte-order behavior is outside the supported contract. |
| General interprocedural aliasing, LTO | The pass uses bounded local tracing. Keep LTO disabled for evaluated use. |

## License

Apache-2.0 WITH LLVM-exception. See [Licence.txt](Licence.txt).
