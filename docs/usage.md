# Usage and CLI

VBE is loaded through the LLVM new pass manager. `clang-14 -fpass-plugin` inserts it at the start of the optimization pipeline. With `opt-14`, pass `-passes=vbe` explicitly to run it on LLVM IR. The plugin operates at compile time.

For example, build the public telemetry application with the two wire regions selected:

```sh
plugin="$PWD/build/VBE.so"
export VBE_REGIONS="$PWD/examples/telemetry/telemetry.regions"
export VBE_STRICT=1
clang-14 -O3 -g -fpass-plugin="$plugin" \
    examples/telemetry/main.c examples/telemetry/wire.c examples/telemetry/engine.c \
    -o build/telemetry-vbe
```

To inspect rewritten LLVM IR, emit typed-pointer IR with Clang 14 and run the VBE pipeline in `opt`:

```sh
clang-14 -O0 -g -S -emit-llvm examples/telemetry/wire.c -o build/wire.ll
opt-14 -load-pass-plugin "$plugin" -passes=vbe -verify-each -S \
    build/wire.ll -o build/wire.vbe.ll
```

Apply the pass once per translation unit. Recompile translation units when changing rules. Keep LTO disabled. See the [build guide](build.md) for the checked toolchain and [region file reference](regions.md) for selecting objects and functions.

## Environment variables

| Name | Default | Meaning |
| --- | --- | --- |
| `VBE_REGIONS` | Looks for `vbe.regions` in the compiler working directory | Path to the region file. The plugin reads it on first use in a compiler process. Prefer an absolute path in a multi-file build and verify the file is readable. |
| `VBE_STRICT` | Disabled | The exact value `1` makes a detected mixed-order access a compilation error. Unset and other values leave warning behavior enabled. |
| `VBE_REPORT` | Disabled | The exact value `1` enables tab-separated transformation records on standard error. |

## Transformation report

Build serially when capturing a report so records from parallel compilers cannot interleave. This example emits reports from the public telemetry sample and summarizes them as JSON:

```sh
VBE_REPORT=1 clang-14 -O3 -g -fpass-plugin="$plugin" \
    -c examples/telemetry/wire.c -o build/telemetry-wire.o 2>build/vbe.log
python3 tests/public/report.py build/vbe.log
```

Every record contains six tab-separated fields, in order:

| Field | Content |
| --- | --- |
| Prefix | `VBE_REPORT` |
| Source | LLVM module source file name |
| Symbol | Containing function name, or the global name for an initializer |
| Kind | `load`, `store`, `memcpy` or `initializer` |
| Reason | `explicit-big`, `packed-field` or `default-big` for converted scalar accesses and the applicable reason for an initializer. `memcpy` records include separate `dst=…;src=…` reasons, which can also include a host-order classification. |
| Count | `1` for a scalar load, store or rewritten initializer. For `memcpy`, the number of generated scalar swaps. |

These lines are examples from the command above. Field separators are literal tabs.

```text
VBE_REPORT	examples/telemetry/wire.c	telemetry_process	load	explicit-big	1
VBE_REPORT	examples/telemetry/wire.c	telemetry_process	memcpy	dst=explicit-big;src=host-constant	1
```

The report counts transformation sites before optimization. Unchanged accesses are omitted. A mixed-order diagnostic is emitted separately. The summarizer counts sites and swaps by kind and reason and tallies the diagnostic severities. Share the summary when source paths or symbols are sensitive.

## Diagnosing mixed pointer origins

VBE diagnoses a mixed-order access when tracing finds alternatives with known and different storage orders at a `select`, `phi` or pointer spill. With `-g`, the diagnostic can point to the C source location. The public boundary test shows a typical example from `tests/public/boundaries.c`:

```text
tests/public/boundaries.c:16:12: warning: VBE: ambiguous byte order at a mixed-endian pointer access
```

The default emits a warning and continues with the class derived from merged evidence. In the boundary example, an explicit host-order origin takes precedence, so the pass skips the swap even on the big-endian branch. In other cases, merged big-endian evidence may cause conversion on all branches. Either outcome can read or write the wrong bytes for one of the alternatives. Inspect the origins in the source and IR. If different orders are intentional, separate the access by branch before joining the resulting computation values, or bring both sources to the same representation at an explicit interface. When a rule is wrong, correct it and replay a byte-level fixture for both branches.

Use `VBE_STRICT=1` in CI for application builds so detected disagreements fail the build. Pair it with byte-level tests and review of rule changes. Strict mode only covers ambiguities within the pass's analysis and an exemption can bypass the diagnostic. The public regression runner tests warning and strict error behavior explicitly.
