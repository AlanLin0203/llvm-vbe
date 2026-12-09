# Telemetry stream example

This self-contained example uses three C sources, `telemetry.h`, the two named wire regions in `telemetry.regions`, and a synthetic input stream. The three translation units separate binary stream I/O, byte-ordered records and host-order application state. `wire.c` passes an unpacked command and state across the translation-unit boundary to `engine.c`.

On x86-64 Linux, the plain build, the VBE build and the manual conversion build share the same frame processing, CRC, stream I/O and application code. The optional AArch64 big-endian reference uses the same sources. The plain x86 build is the negative control. VBE converts the selected record accesses, including a fixed-size copy from a native-order calibration constant into a packed reply field. The normal C struct used by the application remains native order. The use of packed structures requires GNU-compatible C extensions and 32-bit `float` and 64-bit `double` with IEEE-754 representation.

## Reproducing the checks

From the VBE source directory, with CMake and LLVM/Clang 14 installed:

```sh
cmake -S . -B /tmp/vbe-build -DLLVM_DIR="$(llvm-config-14 --cmakedir)"
cmake --build /tmp/vbe-build
python3 examples/telemetry/run.py /tmp/vbe-build/VBE.so
```

The Python runner generates a deterministic binary stream and expected responses with `struct` and the standard library's `binascii.crc_hqx`. It independently checks every reply's stored CRC and compares every byte of every reply with the expected stream. It also checks the exit status and completed response for a stream with a partial final request. The fixture covers query, sample accumulation, channel selection, checksum and magic rejection, invalid opcode, out-of-range channel, bad sample (including NaN) and accumulator overflow. Clang compiles and links the three x86 variants at each level from `-O0` to `-O3` without LTO.

Add `--cross-cc /path/to/aarch64_be-linux-musl-gcc --qemu /path/to/qemu-aarch64_be` to check an independently compiled, statically linked, big-endian reference binary. The [build guide](../../docs/build.md#optional-big-endian-reference) describes how to obtain these tools. Use `--opt-level=-O3 --coverage` for native source coverage (requires the matching `llvm-profdata` and `llvm-cov` and the Clang profiling runtime).

To time a larger unpaced stream, combine the cross compiler and emulator options with `--opt-level=-O3 --benchmark-json /path/to/timing.json`. By default this runs one warm-up per backend and 12 alternating pairs on a single logical CPU, with 550,000 requests per process and an exact output check on each run. Process CPU time measures the child process, and wall time includes process startup and pipe I/O. The comparison includes the effects of compiler, system libraries, guest architecture and QEMU user-mode translation.

For the native x86-64 comparison, run `python3 examples/telemetry/run.py /tmp/vbe-build/VBE.so --opt-level=-O3 --native-json /tmp/native-timing.json`. This mode uses the same Clang compiler and same binary input stream in both builds. It requires GNU `time` at `/usr/bin/time` (the `time` package on Ubuntu) to measure peak resident memory. Wall and CPU times include the measurement launcher. The runner checks the VBE output against the oracle and checks the plain build's output for length and stability. The plain build misreads the big-endian magic number and takes the rejection path. This timing comparison includes both the conversions and the difference in application work.

To compare two native builds that both pass the oracle, run:

```sh
python3 examples/telemetry/run.py /tmp/vbe-build/VBE.so \
    --opt-level=-O3 --manual-json /tmp/manual-timing.json
```

The manual build uses the same Clang, options and three translation units, with `TELEMETRY_MANUAL_ENDIAN` enabling explicit byte swaps in `wire.c` in place of the plugin. Its 11 conversion sites comprise four request reads and seven reply writes, including the calibration field and CRC. The echoed sequence is copied as stored bytes. I/O and engine code are shared unmodified. The VBE build uses `telemetry.regions`, with two named wire regions and a function rule for the record I/O boundary. These counts describe the public example. Both variants must match the independent expected stream on each warm-up and timed run. GNU `time` supplies peak RSS. The JSON file contains paired wall time, child CPU time, peak RSS, output digests and the quartiles of within-pair VBE/manual ratios. Wall and CPU times include the same measurement launcher for both variants.

Use `--opt-level=-O3 --compile-json /path/to/build-timing.json` to measure the compile-and-link cost with and without VBE. Both sides build the same three sources with Clang and the same optimization flags, including a serial compilation and link on one logical CPU. The runner checks both builds before timing and disables transformation reporting for measured VBE builds.

## Checking a reply layout change

Widen the accepted-count field in the reply from 16 to 32 bits and leave the application counter at 16 bits. In both builds the wire declaration changes in `wire.c`, the frame length changes in `telemetry.h`, and the expected reply layout changes in the Python oracle. The existing input fixture, CRC algorithm and VBE rules still apply.

From the repository root, make the changes in a temporary copy. Set `plugin` to an absolute path for the local build or the bundled `VBE.so`.

```sh
plugin="$PWD/build/VBE.so"
demo=$(mktemp -d)
cp -R examples/telemetry/. "$demo"
sed -i 's/uint16_t accepted;/uint32_t accepted;/' "$demo/wire.c"
sed -i 's/REPLY_BYTES = 28/REPLY_BYTES = 30/' "$demo/telemetry.h"
sed -i 's/>HHBBHHIfd/>HHBBIHIfd/' "$demo/run.py"
VBE_STRICT=1 python3 "$demo/run.py" "$plugin" --opt-level=-O3
```

VBE matches all 110 expected 30-byte replies. The manual build still uses the 16-bit converter and fails at reply 2. Update the width of that converter and check both builds again.

```sh
sed -i 's/wire_u16(state.accepted)/wire_u32(state.accepted)/' "$demo/wire.c"
VBE_STRICT=1 python3 "$demo/run.py" "$plugin"
```

At each level from `-O0` to `-O3`, both builds should match all 110 replies and reject the truncated request. The plain x86 control should still differ from the oracle.

## Wire format

Both streams are binary and consecutive records need no separator. Multibyte fields use big endian. The request fields are magic `0x544d`, sequence, 32-bit sample increment, 32-bit floating-point sample, opcode, channel and CRC-16. The reply fields are magic `0x5452`, echoed sequence, status, channel, 16-bit accepted count, 16-bit rejected count, 32-bit accumulator, last 32-bit sample, 64-bit calibration and CRC-16. The CRC covers all preceding bytes in its record and uses polynomial `0x1021`, initial state `0xffff`, no reflection and no final XOR. Query does not alter the state. Sample and channel commands increment the accepted count only on success. The two 16-bit counters wrap modulo 65,536.
