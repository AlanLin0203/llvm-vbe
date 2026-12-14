# Volatile scalar boundary

From the repository root, run `python3 examples/volatile_field/volatile_field.py build/VBE.so`. Optionally supply `--cross-cc /path/to/aarch64_be-linux-musl-gcc --qemu /path/to/qemu-aarch64_be` for the big-endian control.

For every unsigned 16-bit value the program stores the value in ordinary and volatile objects. It emits two bytes from each. It then overwrites the volatile object with known big-endian bytes and emits the decoded value in network order. The independent input prevents an incorrect store and load from cancelling. The Python oracle checks every byte and the number of wide volatile IR operations.

| Build | Ordinary store errors | Volatile store errors | Volatile load errors |
| --- | ---: | ---: | ---: |
| Plain x86 | 65280 | 65280 | 65280 |
| VBE warnings | 0 | 65280 | 65280 |
| VBE strict with both selected | Build rejected | | |
| Strict with explicit conversion at the volatile boundary | 0 | 0 | 0 |
| Optional big-endian control | 0 | 0 | 0 |

These counts apply separately at each optimization level from `-O0` through `-O3`. The 256 equal-byte values do not distinguish the orders. The explicit variant selects host order for the volatile object, swaps the scalar on each side of that interface and retains automatic conversion for the ordinary object. The byte probes are instrumentation for single-threaded memory. Device registers and concurrent updates require separate analysis.
