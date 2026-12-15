# Reproduce the public tests

Install the [LLVM 14 build dependencies](build.md) on x86-64 Linux. From the repository root, run

```sh
bash tools/check_public.sh
bash tools/check_layout_change.sh build/VBE.so
```

The first command builds the plugin and runs the regression tests. The origin, trace-depth and pointer-container suites should pass 32, 24 and 32 checks respectively. Some checks deliberately compile invalid cases and verify that strict mode rejects them.

The [telemetry replay](../examples/telemetry/README.md) checks 110 replies against a byte oracle at each optimization level from `-O0` to `-O3`. The layout test widens the reply counter in a temporary copy. The original manual conversion should first disagree at reply 2. After the conversion is updated, both implementations should match all 110 replies.

For protocol and diagnostic fixtures, see the [CCSDS header](../examples/ccsds/README.md) and [volatile field](../examples/volatile_field/README.md) examples.

## Published measurements

The [v1.0.3 source archive](https://github.com/AlanLin0203/llvm-vbe/archive/refs/tags/v1.0.3.zip) includes the original measurements, the packed-record benchmark and the statistics checker. Extract it and run `python3 tools/check_measurements.py` from the extracted project root. The [versioned guide](https://github.com/AlanLin0203/llvm-vbe/blob/v1.0.3/docs/reproduction.md) maps the public results to commands and data files.
