# VBE

Virtual Big-Endian (VBE) is an LLVM pass plugin for compiling selected big-endian C storage into native little-endian programs. It is intended for host-side tests of source-available software and protocol code. Device interfaces and structure layouts still need to be adapted to the host where applicable.

## Build on x86-64 Linux

Use CMake 3.20 or later, LLVM 14 development libraries and tools, Clang 14, a C++ compiler, and Python 3. For example, on Ubuntu 22.04 install `build-essential cmake llvm-14 llvm-14-dev clang-14 python3 binutils`, then run these commands from the repository root.

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLLVM_DIR="$(llvm-config-14 --cmakedir)"
cmake --build build --parallel
plugin="$PWD/build/VBE.so"
for opt in -O0 -O1 -O2 -O3; do
    python3 tests/public/run.py "$plugin" --opt-level="$opt"
done
VBE_REGIONS=/dev/null opt-14 -load-pass-plugin "$plugin" -passes=vbe \
    -verify-each -S tests/public/memcpy_alignment.ll | FileCheck-14 tests/public/memcpy_alignment.ll
```

The synthetic benchmark compares the generated code and CPU time of a packed-record loop against manual conversions. Run `python3 tests/public/benchmark.py "$plugin" --opt-level=-O3`. The [multi-file telemetry example](examples/telemetry/README.md) has its own build and replay instructions.

## Region rules

Set `VBE_REGIONS` to the absolute path of a region file during compilation. Load the pass with `clang-14 -fpass-plugin=/path/to/VBE.so`. For existing LLVM IR use the module pipeline `opt-14 -load-pass-plugin /path/to/VBE.so -passes=vbe`. Rebuild affected files after editing the rules.

One directive is read per line. Blank lines and lines starting with `#` are skipped. A complete rule file for `tests/public/record.c` is:

```text
default big
little host_increment
```

`default big` or `default little` sets the fallback. `global NAME` and `little NAME` select big or little endian for a global by IR symbol name. `func NAME` supplies big-endian provenance for pointer parameters. `func-little NAME` excludes the function from conversion. `little-type PATTERN` selects host order when an IR structure type name contains the pattern. Packed structure member accesses can be classified big endian. Host interfaces, shared types and constants require explicit review when adopting `default big`.

`VBE_REPORT=1` writes tab-separated transformation records to the compiler's standard error stream. Each line contains the `VBE_REPORT` prefix, IR source file, function or global name, transformation kind, classification reason and count. For `memcpy` the count is the number of generated element swaps. An `initializer` record marks a compile-time rewrite. These are static transformation events before optimization. Use a serial build for a stable log. An access with detected mixed-endian pointer sources emits a warning and uses the host-order fallback by default. `VBE_STRICT=1` rejects such uses before code generation. Both settings are evaluated at compile time.

Run `python3 tests/public/report.py BUILD_LOG` to summarize a captured build log. To keep path and symbol names private, share the summary rather than the raw report.

## Scope

Run with link-time optimization disabled. The implementation focuses on 16-, 32- and 64-bit integers and 32- and 64-bit floating-point values. Fixed-length `llvm.memcpy` conversion requires an identifiable destination scalar element type. Bitfields, arbitrary unions and aggregates, vectors, MMIO, volatile or atomic access semantics, `memmove`, `memset`, variable-length copies and inline assembly fall outside the tested contract. A region rule is an assumption about storage. Use a byte-level oracle or a verified big-endian build before relying on a converted program.

## License

Apache-2.0 WITH LLVM-exception. See [Licence.txt](Licence.txt).
