# Reproduce the public experiments

The public inputs are synthetic. The telemetry, CCSDS primary-header and packed-record runners generate their fixtures and expected outputs independently of the plugin. A reproduction package, when distributed with the paper, contains a source snapshot, the evaluated native plugin, benchmark JSON records and a SHA-256 manifest.

| Paper item | Public evidence and reproduction scope |
| --- | --- |
| Fig. 1, software architecture | The diagram describes the pipeline. The source and CLI example show how its stages are used. |
| Table 1, related tools | The cited papers and compiler manual support the qualitative descriptions. |
| Tables 2–3, rule grammar and diagnostics | The rule and usage manuals document the implemented cases. Run the public checks to verify the exercised parser, diagnostic and transformation behavior. |
| CCSDS primary-header example | The [example guide](../examples/ccsds/README.md) gives commands for the independent oracle, big-endian reference and native sanitizer checks. |
| QEMU and native VBE wall time | The telemetry runner repeats the comparison with big-endian AArch64 musl GCC and QEMU user mode. The package records the paired observations and tool versions. |
| Table 4, equivalent native execution and build timings | Execution rows use `telemetry-manual-O3.json` (`--manual-json`) and the build row uses `telemetry-build-O3.json` (`--compile-json`). GNU time supplies peak RSS. The negative control is recorded separately in `telemetry-native-O3.json`. |
| Satellite replay (Table 5) | The article supplies aggregate results. Case sources, rule file, replay scripts, inputs, captures and case-specific oracle are restricted. |

## Quick start

The current tree keeps the plugin in `src/VBE.cpp` and the license in `LICENSE.txt`. The v1.0.0 archive keeps the same files at `VBE.cpp` and `Licence.txt`. Both layouts build from the repository root.

Use x86-64 Linux and the LLVM 14 prerequisites in the [build guide](build.md). The [v1.0.0 source snapshot](https://github.com/AlanLin0203/llvm-vbe/tree/v1.0.0) matches the paper's reproduction package. For that snapshot and the extracted package, supply the LLVM header directory explicitly on systems without a global `llvm/` include directory:

```sh
export CPLUS_INCLUDE_PATH="$(llvm-config-14 --includedir)${CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}"
```

The current CMake target obtains this directory from LLVM directly. For either version, run the following from the project root:

```sh
bash tools/check_public.sh
```

This builds a Release plugin and runs the public tests and a build-wide check of the example's named region rules. Each of the four optimization levels from `-O0` through `-O3` should print a line like this:

```text
-O3: VBE matched 110/110 replies of 28 bytes, including CRCs. Truncated input rejected. Uninstrumented x86 differed on 110/110 replies.
```

The manual x86 telemetry variant should also match 110/110 at each level. The scalar test should show `record/vbe: PASS matched=True` and `record/manual: PASS matched=True`. The corresponding record is 35 bytes. The plain build is an intentional byte-order mismatch control, so `record/plain: PASS matched=False` is expected. The pointer-slot test should report `storage/reaching-pointer-stores: PASS` at each level. It checks that dereferencing a local structure field reads the selected `0x1234` value, sequential pointer reassignment reads each storage order correctly, and a field-mediated write stores the bytes `9a bc`. The packed-initializer fixture checks that `default little` warns for a nonzero selected field, strict mode rejects it, and host-order exceptions and zero initialization are accepted. The alignment and packed-initializer checks succeed silently. The rule check reports zero misses and ambiguities for telemetry, then verifies that declaration-only and duplicate definitions are rejected. If the optional QEMU tools are supplied to the telemetry runner, it should additionally report 110 exact reference replies at each requested optimization level.

If the package contains `SHA256SUMS`, run `sha256sum -c SHA256SUMS` before using its binary. For a fresh build, verify the new binary with the tests above. Its SHA-256 can differ if the toolchain, build paths or build options differ.

## Timing and coverage

Run these commands from the same directory. Supply the paths to the optional tools if running the QEMU comparison. The [telemetry guide](../examples/telemetry/README.md) explains the controls and tool requirements.

```sh
plugin="$PWD/build/VBE.so"
export VBE_STRICT=1 VBE_REPORT=0
python3 examples/telemetry/run.py "$plugin" --opt-level=-O3 --native-json telemetry-native-O3.json
python3 examples/telemetry/run.py "$plugin" --opt-level=-O3 --manual-json telemetry-manual-O3.json
python3 examples/telemetry/run.py "$plugin" --opt-level=-O3 --compile-json telemetry-build-O3.json
python3 examples/telemetry/run.py "$plugin" --opt-level=-O3 --benchmark-json telemetry-qemu-O3.json \
    --cross-cc /path/to/aarch64_be-linux-musl-gcc --qemu /path/to/qemu-aarch64_be
python3 examples/telemetry/run.py "$plugin" --opt-level=-O3 --coverage
python3 tests/public/benchmark.py "$plugin" --opt-level=-O2
python3 tests/public/benchmark.py "$plugin" --opt-level=-O3
```

The telemetry timings use twelve alternating pairs after warm-up. Each execution run consumes 550,000 requests. Use `--cpu 10` to select the logical CPU used for the original measurements when it is available. Without this option the runner picks the highest available logical CPU. The JSON records include individual samples and first quartile, median and third quartile. The packed-record benchmark checks the same bytes for manual and VBE variants and compares the generated code. Timing and memory numbers vary across hosts and tool builds. The optional plain comparison measures the application path that rejects the request magic before CRC and command processing.
