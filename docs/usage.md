# Usage and CLI

VBE is loaded through the LLVM new pass manager. `clang-14 -fpass-plugin` inserts it at the start of the optimization pipeline. With `opt-14`, pass `-passes=vbe` explicitly to run it on LLVM IR. The plugin operates at compile time.

For example, build the public telemetry application with the two wire regions selected:

```sh
plugin="$PWD/build/VBE.so"
export VBE_REGIONS="$PWD/examples/telemetry/telemetry.regions"
export VBE_STRICT=1
VBE_REPORT=1 clang-14 -O3 -g -fno-lto -fpass-plugin="$plugin" \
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
| `VBE_REGIONS` | Reports an unset variable and tries `vbe.regions` in the working directory in warning mode | Path to a readable rule file. Prefer an absolute path so all compiler invocations use the same file. |
| `VBE_STRICT` | Disabled | The exact value `1` rejects rule-file errors, detected mixed-order accesses and diagnosed unsupported operations. Unset and other values retain warnings. |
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

## Check rule names across translation units

`tools/check_region_symbols.py` takes the same region file and the full set of LLVM 14 IR modules before applying VBE. It warns if an exact `global`, `little`, `func` or `func-little` rule matches zero or multiple definitions in the supplied modules. Use `--strict` to treat these diagnostics as errors. For the public example:

```sh
mkdir -p build/ir
for unit in main wire engine; do
    clang-14 -O0 -S -emit-llvm "examples/telemetry/$unit.c" -o "build/ir/$unit.ll"
done
python3 tools/check_region_symbols.py --strict \
    examples/telemetry/telemetry.regions build/ir/main.ll build/ir/wire.ll build/ir/engine.ll
```

Expected output is `Checked 3 exact rules in 3 module(s): 0 unmatched, 0 ambiguous`. Supply the actual modules for a larger build, including definitions for external declarations where available. Multiple definitions of the same name in different modules are ambiguous for a shared rule file. Rename internal symbols or use per-module rule files checked against the modules that use them. The checker accepts `.ll` and `.bc` and checks definitions by kind. Review aliases and structure-name rules separately.

## Diagnosing mixed pointer origins

VBE diagnoses a mixed-order access when traced alternatives at a `select`, `phi` or pointer spill resolve to different orders. For a local spill, the analysis follows pointer stores reaching the load, including separate writes to constant-offset fields of a local aggregate. An unmarked alternative uses the configured fallback. If a call may overwrite a local pointer slot, or the pointer reload itself is volatile or atomic, the trace may lack a proven source. The diagnostic `unresolved local pointer origin` applies to the dependent access, even when another branch has a known order. Use separate typed pointers with visible assignments or handle serialization explicitly at the boundary. With `-g`, the diagnostic can point to the C source location:

```text
tests/public/boundaries.c:16:12: warning: VBE: ambiguous byte order at a mixed-endian pointer access
```

Warning mode leaves an ambiguous scalar access or transfer unchanged. This preserves the compiled host-order access, which can read or write the wrong bytes on a big-endian path. Inspect the origins in the source and IR. If different orders are intentional, separate the access by branch before joining the resulting computation values, or bring both sources to the same representation at an explicit interface. When a rule is wrong, correct it and replay a byte-level fixture for both branches.

The `unresolved pointer load outside a single local slot` diagnostic can occur even on a host-order branch. For a global pointer to big-endian storage, selecting the pointee by name is insufficient if the access path loads that pointer from memory. Prefer direct references. Inspect the emitted IR and test non-symmetric values such as `0x1234` in both directions. See [these executable examples](../tests/public/pointer_containers.py).

Only pointer merges can trigger a mixed-origin diagnostic. A function exemption suppresses its access diagnostics as well as its transformations. Review the pointed-to storage in a debug build when a diagnostic is unclear.

## Copying byte representations

A cross-order fixed-length LLVM copy is eligible when both endpoints prove a homogeneous range of the same supported scalar type covering the whole copy. VBE can follow constant-index addresses from allocations, globals and direct typed arguments. A structure field bounds the range, and a slice of a homogeneous array is limited to its remaining elements. Same-order copies preserve the input bytes. For already-encoded byte buffers, classify both ends in the same order or use an explicit serialization boundary.

## Diagnostic matrix

This table describes handling at the LLVM IR stage. A warning reports an observed condition and permits a build to continue. Compiler errors from the selected strict checks stop code generation.

| Condition | Default behavior | Strict behavior and action |
| --- | --- | --- |
| Unset `VBE_REGIONS`, missing or unreadable file | Warns. If unset, tries the current directory; an unreadable file leaves the rules empty with the built-in little-endian default. | Build error. Supply an explicit readable rule path. |
| Unknown or malformed directive | Warns. Skips invalid directives and preserves a recognized prefix if the only problem is extra trailing tokens. | Build error. Fix the indicated line. |
| Rule name absent from the supplied build or matched by multiple supplied modules | The separate symbol checker warns. The compiler pass runs per module. | Use the checker's own `--strict` with the relevant modules. |
| Pointer loaded from outside one identifiable local slot | Warns and uses the storage path of the pointer as a heuristic for its target. This can add or omit a swap. It includes global pointers and choices between local slot addresses. | Build error. Refer to the object directly or decode each branch before merging values. |
| Pointer trace exceeds 12 edges | Warns and leaves a dependent access unchanged, including a join with a truncated path. | Build error. Simplify the address path or move decoding to an explicit boundary. |
| Unresolved reload from a recognized local pointer slot | Warns and leaves dependent scalar accesses and transfers unchanged. | Build error. Make the reaching assignment visible or convert explicitly. |
| Mixed orders reached by local tracing | Warns and leaves the access unchanged. | Build error. Separate accesses to differently ordered storage or fix the rules. |
| Selected volatile or atomic access, or unsupported scalar, aggregate or vector value type | Warns and leaves the detected access unchanged. | Build error. Isolate device or synchronization operations. Inspect the source and IR for layout-sensitive accesses. |
| Cross-order `llvm.memcpy` with unsupported length or element type, or with an unproven range | Warns and leaves the copy unchanged. | Build error. Use explicit serialization or a provably homogeneous scalar range. |
| Recognized cross-order transfer other than supported `llvm.memcpy`, or recognized selected volatile transfer | Warns and leaves the operation unchanged. This includes recognized `memmove`, inline or unordered atomic copy intrinsics, and direct library `memcpy`/`memmove` calls. | Build error. Use an explicit format conversion at the interface. |
| Unsupported nonzero initializer on a selected writable global, including selection by `default big` | Warns and leaves its initializer unchanged. | Build error. Use supported scalars or arrays, or initialize supported fields explicitly. |
| Unsupported nonzero initializer on a writable packed field selected under `default little` | Warns and leaves its initializer unchanged. The check uses the defining module. | Build error. Initialize the fields with converted stores, or use a matching host-order exception if the field should stay in host order. |
| Unsupported explicitly selected read-only global, apart from scalar or byte storage | Warns and leaves its representation unchanged. | Build error. Use supported scalars or represent already encoded data as bytes. |
| Byte-sized and pointer-valued accesses, same-order ordinary `memcpy`, `memset` | Leaves these operations unchanged without a diagnostic for the construct itself. | Same. Review format boundaries where these operations participate. |
| Bitfields, overlapping unions, padding, uninitialized representation bytes, memory-mapped I/O, inline assembly, LTO | Source-level requirements of these constructs generally cannot be diagnosed from the pass's local trace. An IR load, store or copy can still be processed according to its opcode, type and address evidence. | Strict mode has the same detection boundary. Keep these uses separate or check them manually. |

## CI checks

Use the [LLVM 14 workflow](../.github/workflows/llvm14.yml) or run `bash tools/check_public.sh` locally for the repository's public tests. For an application, export the explicit rule path and `VBE_STRICT=1`, keep LTO disabled, and check all named rules across its modules. Run byte-level fixtures through the real input and output interfaces, and preserve the report summary when reviewing rule changes. Recheck which globals, function boundaries and IR structure names the exceptions target as the application changes.
