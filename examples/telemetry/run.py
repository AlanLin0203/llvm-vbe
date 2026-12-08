#!/usr/bin/env python3
"""Check VBE, manual byte conversion, plain x86 and optional AArch64 BE."""

import argparse
import binascii
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import statistics
import struct
import subprocess
import tempfile
import time


HERE = Path(__file__).resolve().parent
SOURCES = [HERE / name for name in ("main.c", "engine.c", "wire.c")]
COMMAND = struct.Struct(">HHIfBB")
REPLY = struct.Struct(">HHBBHHIfd")
CRC = struct.Struct(">H")
MAX_TOTAL = (1 << 32) - 1


@dataclass(frozen=True)
class Command:
    opcode: int
    delta: int = 0
    sample: float = 0.0
    channel: int = 0
    bad_crc: bool = False
    bad_magic: bool = False


def fixture():
    commands = [
        Command(3),
        Command(1, delta=0x010203, sample=-4.5),
        Command(2, channel=2),
        Command(1, delta=123, sample=17.25, bad_crc=True),
        Command(2, channel=9),
        Command(1, delta=11, sample=129.0),
        Command(7),
        Command(1, delta=1, sample=-128.0),
        Command(1, delta=1, sample=128.0),
        Command(1, delta=1, sample=float("nan")),
        Command(2, channel=1, bad_magic=True),
        Command(2, channel=3),
        Command(3),
        Command(1, delta=MAX_TOTAL, sample=1.25),
    ]
    for step in range(32):
        commands.extend((
            Command(2, channel=(step + 1) % 4),
            Command(1, delta=0x0102 + step, sample=(step - 17) * 0.25),
            Command(3),
        ))
    return commands


def with_crc(payload, corrupt=False):
    checksum = binascii.crc_hqx(payload, 0xFFFF)
    return payload + CRC.pack(checksum ^ int(corrupt))


def make_stream(repeats=1):
    inputs, outputs = bytearray(), bytearray()
    accepted = rejected = total = channel = 0
    sample = 0.0
    for index, command in enumerate(fixture() * repeats, 0x1122):
        sequence = index & 0xFFFF
        payload = COMMAND.pack(0x4142 if command.bad_magic else 0x544D, sequence,
                               command.delta, command.sample, command.opcode, command.channel)
        inputs.extend(with_crc(payload, corrupt=command.bad_crc))

        if command.bad_crc or command.bad_magic:
            status = 1
        elif command.opcode == 3:
            status = 0
        elif command.opcode == 2 and command.channel in range(4):
            channel = command.channel
            accepted += 1
            status = 0
        elif command.opcode == 1 and -128 <= command.sample <= 128 and total + command.delta <= MAX_TOTAL:
            total += command.delta
            sample = command.sample
            accepted += 1
            status = 0
        else:
            status = 2
        rejected += int(status != 0)
        outputs.extend(with_crc(REPLY.pack(0x5452, sequence, status, channel, accepted & 0xFFFF,
                                           rejected & 0xFFFF, total, sample, 1.25)))
    return bytes(inputs), bytes(outputs), len(outputs) // (REPLY.size + CRC.size)


def build_command(compiler, output, flags):
    return [compiler, "-std=c11", "-Wall", "-Wextra", *flags, *SOURCES, "-o", output]


def capture(command, data, returncode=0, env=None):
    result = subprocess.run(command, input=data, capture_output=True, timeout=60, env=env)
    if result.returncode != returncode:
        raise RuntimeError(f"{command[0]} returned {result.returncode}, expected {returncode}: "
                           f"{result.stderr.decode(errors='replace')}")
    return result.stdout


def check(name, output, expected):
    frame_size = REPLY.size + CRC.size
    if len(output) != len(expected):
        raise RuntimeError(f"{name} emitted {len(output)} bytes instead of {len(expected)}")
    for i in range(0, len(output), frame_size):
        frame = output[i:i + frame_size]
        payload, checksum = frame[:-CRC.size], frame[-CRC.size:]
        if CRC.unpack(checksum)[0] != binascii.crc_hqx(payload, 0xFFFF):
            raise RuntimeError(f"{name} reply {i // frame_size + 1} has an invalid CRC")
        if frame != expected[i:i + frame_size]:
            raise RuntimeError(f"{name} reply {i // frame_size + 1} differs from oracle")


def coverage_report(args, vbe_flags, env, directory, data, expected, command_size, reply_size):
    binary = directory / "vbe-coverage"
    normal = directory / "normal.profraw"
    truncated = directory / "truncated.profraw"
    merged = directory / "vbe.profdata"
    subprocess.run(build_command(args.clang, binary, [*vbe_flags, "-fprofile-instr-generate", "-fcoverage-mapping"]),
                   env=env, check=True)
    check("VBE coverage build", capture([binary], data, env={**os.environ, "LLVM_PROFILE_FILE": str(normal)}),
          expected)
    check("VBE coverage build truncated input", capture([binary], data[:command_size + 1], returncode=2,
          env={**os.environ, "LLVM_PROFILE_FILE": str(truncated)}), expected[:reply_size])
    subprocess.run([args.llvm_profdata, "merge", "-sparse", normal, truncated, "-o", merged], check=True)
    subprocess.run([args.llvm_cov, "report", binary, f"-instr-profile={merged}", *SOURCES], check=True)


def timed_process(command, data, env=None):
    cpu_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter()
    output = capture(command, data, env=env)
    wall_seconds = time.perf_counter() - start
    cpu_after = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_seconds = (cpu_after.ru_utime - cpu_before.ru_utime) + (cpu_after.ru_stime - cpu_before.ru_stime)
    return {"wall_seconds": wall_seconds, "cpu_seconds": cpu_seconds}, output


def timed_run(command, data, expected):
    timings, output = timed_process(command, data)
    if output != expected:
        check(str(command[0]), output, expected)
    return timings


def summary(values):
    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {"median": statistics.median(values), "q1": q1, "q3": q3}


def tool_version(executable):
    return subprocess.check_output([executable, "--version"], text=True).splitlines()[0]


def pin_cpu(requested):
    cpus = os.sched_getaffinity(0)
    cpu = requested if requested is not None else max(cpus)
    if cpu not in cpus:
        raise ValueError(f"CPU {cpu} is outside the current affinity mask")
    os.sched_setaffinity(0, {cpu})
    return cpu


def paired_measurements(variants, pairs, sample):
    for name in variants:
        sample(name)
    return [{name: sample(name) for name in (variants if pair % 2 == 0 else variants[::-1])}
            for pair in range(pairs)]


def paired_summary(pairs, numerator, denominator, metrics=("wall_seconds", "cpu_seconds")):
    results = {}
    for metric in metrics:
        results[metric] = {name: summary([pair[name][metric] for pair in pairs])
                           for name in (denominator, numerator)}
        results[metric][f"{numerator}_over_{denominator}"] = summary([
            pair[numerator][metric] / pair[denominator][metric] for pair in pairs])
    return results


def benchmark(args, level, vbe, big):
    cpu = pin_cpu(args.cpu)
    data, expected, frames = make_stream(args.repeats)
    commands = {"vbe": [vbe], "qemu": [args.qemu, big]}
    pairs = paired_measurements(tuple(commands), args.pairs,
                                lambda name: timed_run(commands[name], data, expected))

    report = {
        "optimization": level,
        "kernel": platform.release(),
        "native_compiler": tool_version(args.clang),
        "reference_compiler": tool_version(args.cross_cc),
        "emulator": tool_version(args.qemu),
        "cpu_affinity": cpu,
        "warmup_per_variant": 1,
        "alternating_pair_order": ["vbe-first", "qemu-first"],
        "plugin_sha256": hashlib.sha256(args.plugin.read_bytes()).hexdigest(),
        "request_sha256": hashlib.sha256(data).hexdigest(),
        "expected_sha256": hashlib.sha256(expected).hexdigest(),
        "requests_per_run": frames,
        "input_bytes": len(data),
        "output_bytes": len(expected),
        "pairs": pairs,
        **paired_summary(pairs, "qemu", "vbe"),
    }
    args.benchmark_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Completed {len(pairs)} pairs of {frames} requests; all replies matched. {args.benchmark_json}",
          flush=True)


def native_benchmark(args, level, vbe, baseline, baseline_name, output_json, rss_file):
    """Pair VBE with a native baseline on the same input stream."""
    cpu = pin_cpu(args.cpu)
    data, expected, frames = make_stream(args.repeats)
    commands = {baseline_name: baseline, "vbe": vbe}
    output_digests = {}
    # GNU time determines the peak RSS of the executed child for each run.
    # Wall and CPU times include the small timing launcher in both variants.
    env = {**os.environ, "LC_ALL": "C"}

    def sample(name):
        command = ["/usr/bin/time", "-f", "%M", "-o", rss_file, commands[name]]
        measurements, output = timed_process(command, data, env)
        peak_rss = int(rss_file.read_text(encoding="ascii").strip())
        if peak_rss <= 0:
            raise RuntimeError(f"{name} peak RSS was unavailable")
        measurements["peak_rss_kib"] = peak_rss
        if len(output) != len(expected):
            raise RuntimeError(f"{name} emitted {len(output)} bytes instead of {len(expected)}")
        if name == "plain":
            if output == expected:
                raise RuntimeError("plain x86 did not exhibit the expected endian mismatch")
        elif output != expected:
            check(name, output, expected)
        output_digest = hashlib.sha256(output).hexdigest()
        if output_digest != output_digests.setdefault(name, output_digest):
            raise RuntimeError(f"{name} output changed between runs")
        return measurements

    pairs = paired_measurements(tuple(commands), args.pairs, sample)
    report = {
        "optimization": level,
        "machine": platform.machine(),
        "kernel": platform.release(),
        "native_compiler": tool_version(args.clang),
        "time_version": tool_version("/usr/bin/time"),
        "cpu_affinity": cpu,
        "warmup_per_variant": 1,
        "alternating_pair_order": [f"{baseline_name}-first", "vbe-first"],
        "quantile_method": "inclusive",
        "plugin_sha256": hashlib.sha256(args.plugin.read_bytes()).hexdigest(),
        "request_sha256": hashlib.sha256(data).hexdigest(),
        "expected_sha256": hashlib.sha256(expected).hexdigest(),
        "output_sha256": output_digests,
        "requests_per_run": frames,
        "input_bytes": len(data),
        "output_bytes": len(expected),
        "pairs": pairs,
        **paired_summary(pairs, "vbe", baseline_name, ("wall_seconds", "cpu_seconds", "peak_rss_kib")),
    }
    output_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    validated = ("VBE matched the oracle, and the plain output was stable."
                 if baseline_name == "plain" else "Both builds matched the oracle.")
    print(f"Completed {len(pairs)} native {baseline_name}/VBE pairs of {frames} requests. "
          f"{validated} {output_json}", flush=True)


def compile_benchmark(args, level, output, plain_flags, vbe_flags, vbe_env):
    cpu = pin_cpu(args.cpu)
    # The functional checks in main run before either variant is timed.
    flags = {"plain": plain_flags, "vbe": vbe_flags}
    vbe_env = {**vbe_env, "VBE_REPORT": "0"}

    def sample(name):
        output.unlink(missing_ok=True)
        env = vbe_env if name == "vbe" else None
        measurements, _ = timed_process(build_command(args.clang, output, flags[name]), b"", env)
        return measurements

    pairs = paired_measurements(tuple(flags), args.pairs, sample)
    report = {
        "optimization": level,
        "compiler": tool_version(args.clang),
        "kernel": platform.release(),
        "cpu_affinity": cpu,
        "warmup_per_variant": 1,
        "alternating_pair_order": ["plain-first", "vbe-first"],
        "plugin_sha256": hashlib.sha256(args.plugin.read_bytes()).hexdigest(),
        "vbe_strict": vbe_env.get("VBE_STRICT", "0"),
        "vbe_report": vbe_env["VBE_REPORT"],
        "translation_units": len(SOURCES),
        "pairs": pairs,
        **paired_summary(pairs, "vbe", "plain"),
    }
    args.compile_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Completed {len(pairs)} pairs of compile-and-link timings. {args.compile_json}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path, help="path to the built VBE.so")
    parser.add_argument("--clang", default="clang-14")
    parser.add_argument("--cross-cc", help="optional AArch64 big-endian musl C compiler")
    parser.add_argument("--qemu", help="optional qemu-aarch64_be executable")
    parser.add_argument("--opt-level", choices=("-O0", "-O1", "-O2", "-O3"),
                        help="test one level (default: test all four)")
    parser.add_argument("--coverage", action="store_true", help="report native source coverage at --opt-level")
    parser.add_argument("--llvm-profdata", default="llvm-profdata-14")
    parser.add_argument("--llvm-cov", default="llvm-cov-14")
    parser.add_argument("--benchmark-json", type=Path, help="time VBE and QEMU and write paired samples as JSON")
    parser.add_argument("--native-json", type=Path, help="time plain and VBE native builds with GNU time RSS")
    parser.add_argument("--manual-json", type=Path,
                        help="time oracle-equivalent manual and VBE native builds with GNU time RSS")
    parser.add_argument("--compile-json", type=Path, help="time build with and without VBE and write paired samples")
    parser.add_argument("--repeats", type=int, default=5000, help="repeat the workload in one process (benchmark)")
    parser.add_argument("--pairs", type=int, default=12, help="number of timing pairs per benchmark")
    parser.add_argument("--cpu", type=int, help="logical CPU for timing (default: highest available CPU)")
    args = parser.parse_args()
    if bool(args.cross_cc) != bool(args.qemu):
        parser.error("provide --cross-cc and --qemu together")
    if not args.plugin.is_file():
        parser.error(f"plugin does not exist: {args.plugin}")
    native_timing = args.native_json or args.manual_json
    if (args.coverage or args.benchmark_json or native_timing or args.compile_json) and not args.opt_level:
        parser.error("coverage and benchmark modes require --opt-level")
    if args.benchmark_json and (not args.qemu or args.pairs < 2 or args.repeats < 1):
        parser.error("benchmark mode requires a cross compiler, QEMU, at least two pairs and a positive repeat count")
    if args.compile_json and args.pairs < 2:
        parser.error("compile benchmark mode requires at least two pairs")
    if native_timing and (args.pairs < 2 or args.repeats < 1 or not Path("/usr/bin/time").is_file()):
        parser.error("native benchmark requires GNU time, at least two pairs and a positive repeat count")

    data, expected, frames = make_stream()
    command_size, reply_size = COMMAND.size + CRC.size, REPLY.size + CRC.size
    with tempfile.TemporaryDirectory(prefix="vbe-telemetry-") as temporary:
        build_dir = Path(temporary)
        for level in (args.opt_level,) if args.opt_level else ("-O0", "-O1", "-O2", "-O3"):
            vbe, plain, manual, big = (build_dir / name for name in ("vbe", "plain", "manual", "big"))
            plain_flags = [level, "-fno-lto"]
            if level == "-O0":
                plain_flags.extend(("-Xclang", "-disable-O0-optnone"))
            vbe_flags = [*plain_flags, f"-fpass-plugin={args.plugin.resolve()}"]
            manual_flags = [*plain_flags, "-DTELEMETRY_MANUAL_ENDIAN"]
            vbe_env = {**os.environ, "VBE_REGIONS": str(HERE / "telemetry.regions")}
            subprocess.run(build_command(args.clang, vbe, vbe_flags), env=vbe_env, check=True)
            subprocess.run(build_command(args.clang, plain, plain_flags), check=True)
            subprocess.run(build_command(args.clang, manual, manual_flags), check=True)
            check(f"VBE {level}", capture([vbe], data), expected)
            incomplete = data[:command_size + 1]
            check(f"VBE {level} truncated input", capture([vbe], incomplete, returncode=2), expected[:reply_size])
            baseline = capture([plain], data)
            different = sum(baseline[i:i + reply_size] != expected[i:i + reply_size]
                            for i in range(0, len(expected), reply_size))
            if len(baseline) != len(expected) or different == 0:
                raise RuntimeError(f"plain x86 {level} did not exhibit the expected endian mismatch")
            print(f"{level}: VBE matched {frames}/{frames} replies of {reply_size} bytes, including CRCs. "
                  f"Truncated input rejected. Uninstrumented x86 differed on {different}/{frames} replies.", flush=True)
            check(f"Manual x86 {level}", capture([manual], data), expected)
            check(f"Manual x86 {level} truncated input", capture([manual], incomplete, returncode=2),
                  expected[:reply_size])
            print(f"{level}: Manual x86 matched {frames}/{frames} replies. Truncated input rejected.", flush=True)
            if args.cross_cc:
                subprocess.run(build_command(args.cross_cc, big, [level, "-fno-lto", "-mbig-endian", "-static-pie"]),
                               check=True)
                check(f"AArch64 BE {level}", capture([args.qemu, big], data), expected)
                check(f"AArch64 BE {level} truncated input", capture([args.qemu, big], incomplete, returncode=2),
                      expected[:reply_size])
                print(f"{level}: AArch64 BE under QEMU independently matched {frames}/{frames} replies.", flush=True)
            if args.coverage:
                coverage_report(args, vbe_flags, vbe_env, build_dir, data, expected, command_size, reply_size)
            if args.benchmark_json:
                benchmark(args, level, vbe, big)
            if args.native_json:
                native_benchmark(args, level, vbe, plain, "plain", args.native_json, build_dir / "native-peak-rss.txt")
            if args.manual_json:
                native_benchmark(args, level, vbe, manual, "manual", args.manual_json,
                                 build_dir / "manual-peak-rss.txt")
            if args.compile_json:
                compile_benchmark(args, level, build_dir / "compile-timing", plain_flags, vbe_flags, vbe_env)


if __name__ == "__main__":
    main()
