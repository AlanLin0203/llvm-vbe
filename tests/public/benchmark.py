#!/usr/bin/env python3
"""Compare VBE and explicit byte swaps for the same native x86-64 workload."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import sys
import tempfile


SOURCE_DIR = Path(__file__).resolve().parent
RECORD = struct.Struct(">HQIHffd")


def source_records(count):
    for i in range(count):
        yield (0xCDEF, 0x0102030405060708 + i, 0x01020000 + i, (0x0123 + 3 * i) & 0xFFFF,
               i % 64 - 31.5, i % 32 + 0.5, i % 32 + 1.25)


def pack_records(records):
    return b"".join(RECORD.pack(*record) for record in records)


def expected_records(records, sweeps):
    sign = -1 if sweeps % 2 else 1
    for reserved, tick, count, flags, accumulated, phase, pressure in records:
        yield (reserved, (tick + 73 * sweeps) & 0xFFFFFFFFFFFFFFFF,
               (count + 17 * sweeps) & 0xFFFFFFFF,
               flags ^ (0xA503 if sweeps % 2 else 0),
               accumulated + 0.25 * sweeps, sign * phase, sign * pressure)


def build(clang, plugin, directory, build_flags):
    flags = [clang, *build_flags]
    regions = directory / "bench.regions"
    # The packed-field heuristic applies to wire fields. The loop and count use host order.
    regions.write_text("default little\n", encoding="ascii")
    driver = directory / "driver.o"
    subprocess.run([*flags, "-c", str(SOURCE_DIR / "bench_driver.c"), "-o", str(driver)], check=True)
    binaries = {}
    kernel_text = {}
    for label, options in (("manual", ["-DMANUAL_ENDIAN_CONVERSION"]),
                           ("vbe", [f"-fpass-plugin={plugin}"])):
        kernel = directory / f"{label}.o"
        binary = directory / label
        subprocess.run([*flags, *options, "-c", str(SOURCE_DIR / "bench_kernel.c"), "-o", str(kernel)],
                       check=True, env=dict(os.environ, VBE_REGIONS=str(regions)))
        subprocess.run([clang, "-fno-lto", str(driver), str(kernel), "-o", str(binary)], check=True)
        binaries[label] = binary
        code = directory / f"{label}.text"
        subprocess.run(["objcopy", "-O", "binary", "-j", ".text", str(kernel), str(code)], check=True)
        code_bytes = code.read_bytes()
        kernel_text[label] = {"bytes": len(code_bytes), "sha256": sha256(code_bytes).hexdigest()}
    return binaries, kernel_text


def measure(binary, count, sweeps, input_bytes, expected_bytes):
    process = subprocess.run([str(binary), str(count), str(sweeps)], input=input_bytes,
                             capture_output=True, check=True)
    if process.stdout != expected_bytes:
        raise ValueError(f"{binary.name} differs from the independent byte oracle")
    return float(process.stderr)


def summary(samples):
    q1, _, q3 = statistics.quantiles(samples, n=4, method="inclusive")
    return {"min": min(samples), "q1": q1, "median": statistics.median(samples),
            "q3": q3, "max": max(samples)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path)
    parser.add_argument("--clang", default="clang-14")
    parser.add_argument("--opt-level", choices=("-O2", "-O3"), default="-O2")
    parser.add_argument("--records", type=int, default=4096)
    parser.add_argument("--sweeps", type=int, default=32767)
    parser.add_argument("--pairs", type=int, default=12)
    parser.add_argument("--cpu", type=int, help="Linux logical CPU (default highest available CPU)")
    args = parser.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.byteorder != "little":
        parser.error("this benchmark requires a little-endian x86-64 Linux host")
    if not 1 <= args.records <= 32768 or not 1 <= args.sweeps <= 65535 or args.pairs < 2:
        parser.error("provide 1–32768 records, 1–65535 sweeps, and at least two pairs")
    available_cpus = os.sched_getaffinity(0)
    cpu = max(available_cpus) if args.cpu is None else args.cpu
    if cpu not in available_cpus:
        parser.error(f"CPU {cpu} is not available in the current affinity mask")
    os.sched_setaffinity(0, {cpu})

    plugin = args.plugin.resolve(strict=True)
    build_flags = ("-std=c11", args.opt_level, "-fno-lto")
    input_records = list(source_records(args.records))
    input_bytes = pack_records(input_records)
    expected_bytes = pack_records(expected_records(input_records, args.sweeps))

    pairs = []
    with tempfile.TemporaryDirectory(prefix="vbe-benchmark-") as temp:
        binaries, kernel_text = build(args.clang, plugin, Path(temp), build_flags)
        for name, binary in binaries.items():
            measure(binary, args.records, args.sweeps, input_bytes, expected_bytes)
        for i in range(args.pairs):
            order = ("manual", "vbe") if i % 2 == 0 else ("vbe", "manual")
            pairs.append({name: measure(binaries[name], args.records, args.sweeps, input_bytes, expected_bytes)
                          for name in order})

    print(json.dumps({
        "compiler": subprocess.check_output([args.clang, "--version"], text=True).splitlines()[0],
        "kernel": platform.release(),
        "build_flags": build_flags,
        "cpu_affinity": cpu,
        "vbe_plugin_sha256": sha256(plugin.read_bytes()).hexdigest(),
        "input_sha256": sha256(input_bytes).hexdigest(),
        "records": args.records,
        "record_size_bytes": RECORD.size,
        "sweeps": args.sweeps,
        "records_processed_per_run": args.records * args.sweeps,
        "unmeasured_warmup_runs_per_variant": 1,
        "pair_order": "manual/vbe first; alternate every pair",
        "clock": "CLOCK_PROCESS_CPUTIME_ID",
        "expected_output_sha256": sha256(expected_bytes).hexdigest(),
        "kernel_text": kernel_text,
        "paired_cpu_seconds": pairs,
        "manual_cpu_seconds": summary([pair["manual"] for pair in pairs]),
        "vbe_cpu_seconds": summary([pair["vbe"] for pair in pairs]),
        "paired_vbe_to_manual_ratio": summary([pair["vbe"] / pair["manual"] for pair in pairs]),
    }, indent=2))


if __name__ == "__main__":
    main()
