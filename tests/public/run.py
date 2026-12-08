#!/usr/bin/env python3
"""Check synthetic records, scalar initializers, region and access diagnostics."""

import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile


SOURCE_DIR = Path(__file__).resolve().parent
RECORD_FORMAT = struct.Struct(">Q2dIHfB")
EXPECTED_RECORD = RECORD_FORMAT.pack(
    0x0102030405060719, 1.25, -4.5, 0x0102030D, 0x0120, 3.0, 0xA5
)
EXPECTED_BOUNDARIES = {
    "initial16": "1122",
    "initial32": "11223344",
    "initial64": "0102030405060708",
    "initial_float": "1.25",
    "initial_double": "-4.50",
    "initial_host": "11223344",
    "wire_first_byte": "11",
    "host_first_byte": "44",
    "direct_wire": "01234567",
    # Non-strict builds preserve the old host-order fallback after warning.
    "selected_wire": "67452301",
    "selected_host": "01234567",
}
AMBIGUITY = "VBE: ambiguous byte order at a mixed-endian pointer access"


def compile_example(clang, work, source, name, opt_level, flags, regions=None, *, strict=False, report=False):
    binary = work / name
    environment = os.environ.copy()
    if regions is not None:
        environment["VBE_REGIONS"] = str(SOURCE_DIR / regions)
    environment["VBE_STRICT"] = "1" if strict else "0"
    environment["VBE_REPORT"] = "1" if report else "0"
    compilation = subprocess.run(
        [clang, "-std=c11", opt_level, *flags, str(SOURCE_DIR / source), "-o", str(binary)],
        env=environment, capture_output=True, text=True,
    )
    return binary, compilation


def run_example(binary, compilation):
    if compilation.returncode:
        raise RuntimeError(compilation.stderr)
    return subprocess.check_output([str(binary)])


def check_diagnostics(opt, work, plugin):
    def transform(region_file=None, *, strict=False):
        environment = {**os.environ, "VBE_REPORT": "1", "VBE_STRICT": str(int(strict))}
        if region_file is None:
            environment.pop("VBE_REGIONS", None)
        else:
            environment["VBE_REGIONS"] = str(region_file)
        return subprocess.run(
            [opt, "-load-pass-plugin", str(plugin), "-passes=vbe", "-verify-each",
             "-S", str(SOURCE_DIR / "diagnostics.ll"), "-o", "-"],
            env=environment, cwd=work, capture_output=True, text=True,
        )

    region_file = work / "checked.regions"
    region_file.write_text(
        "default little # inline comment\n"
        "global wire\nglobal wire_bytes\nglobal wire_vector\n"
        "little-type-exact struct.HostConfig\n",
        encoding="ascii",
    )
    normal = transform(region_file)
    strict = transform(region_file, strict=True)
    missing = work / "missing.regions"
    missing_warn = transform(missing)
    missing_strict = transform(missing, strict=True)
    unset = transform()
    (work / "vbe.regions").write_text("default little\n", encoding="ascii")
    fallback = transform()
    malformed_file = work / "malformed.regions"
    malformed_cases = (
        ("default middle", "expected 'default big' or 'default little'"),
        ("unknown yes", "unknown region directive"),
        ("func", "missing region rule argument"),
        ("default little extra", "unexpected tokens after region rule argument"),
    )
    # opt stops on the first LLVM error, so check each malformed rule separately.
    malformed_rejected = True
    for rule, message in malformed_cases:
        malformed_file.write_text(rule + "\n", encoding="ascii")
        result = transform(malformed_file, strict=True)
        malformed_rejected &= result.returncode != 0 and message in result.stderr

    warnings = (
        "selected volatile or atomic access left unchanged",
        "selected access with unsupported value type left unchanged",
        "cross-order memcpy without a supported constant length left unchanged",
        "cross-order memcpy with unresolved or unsupported elements left unchanged",
        "unsupported memory transfer left unchanged",
    )
    report_names = [line.split("\t")[2] for line in normal.stderr.splitlines()
                    if line.startswith("VBE_REPORT\t")]

    def has_diagnostic(result, severity, message):
        return any(line.startswith(f"{severity}: ") and f"VBE: {message}" in line
                   for line in result.stderr.splitlines())

    return {
        "unsupported-warning": normal.returncode == 0 and
            all(has_diagnostic(normal, "warning", message) for message in warnings),
        "unsupported-strict": strict.returncode != 0 and
            any(has_diagnostic(strict, "error", message) for message in warnings),
        "exact-type": report_names == ["shadow_wire"],
        "missing-warning": missing_warn.returncode == 0 and
            "warning: VBE: cannot open region file" in missing_warn.stderr,
        "missing-strict": missing_strict.returncode != 0 and
            "error: VBE: cannot open region file" in missing_strict.stderr,
        "unset-without-fallback": unset.returncode == 0 and
            "warning: VBE: VBE_REGIONS is unset" in unset.stderr and
            "warning: VBE: cannot open region file" in unset.stderr,
        "unset-with-fallback": fallback.returncode == 0 and
            "warning: VBE: VBE_REGIONS is unset" in fallback.stderr and
            "cannot open region file" not in fallback.stderr,
        "malformed-strict": malformed_rejected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path, help="path to VBE.so built with LLVM 14")
    parser.add_argument("--clang", default="clang-14")
    parser.add_argument("--opt", default="opt-14")
    parser.add_argument("--opt-level", choices=("-O0", "-O1", "-O2", "-O3"), default="-O0")
    args = parser.parse_args()
    plugin = args.plugin.resolve(strict=True)
    plugin_flags = [f"-fpass-plugin={plugin}"]
    failed = False
    with tempfile.TemporaryDirectory(prefix="vbe-public-") as temp:
        work = Path(temp)
        for name, flags, regions, expect_match in (
            ("plain", [], None, False),
            ("manual", ["-DMANUAL_ENDIAN_CONVERSION"], None, True),
            ("vbe", plugin_flags, "record.regions", True),
        ):
            record = run_example(*compile_example(
                args.clang, work, "record.c", name, args.opt_level, flags, regions,
                strict=regions is not None,
            ))
            matched = record == EXPECTED_RECORD
            status = "PASS" if matched == expect_match else "FAIL"
            print(f"record/{name}: {status} matched={matched} output={record.hex()}")
            failed |= matched != expect_match

        boundary_args = (args.clang, work, "boundaries.c", "boundaries", args.opt_level,
                         plugin_flags, "boundaries.regions")
        binary, compilation = compile_example(*boundary_args, report=True)
        output = run_example(binary, compilation)
        actual = dict(line.split("=", 1) for line in output.decode("ascii").splitlines())
        reports = [line.split("\t") for line in compilation.stderr.splitlines()
                   if line.startswith("VBE_REPORT\t")]
        initializer_reports = {line[2] for line in reports
                               if len(line) == 6 and line[3:] == ["initializer", "default-big", "1"]}
        _, rejected = compile_example(*boundary_args, strict=True)
        for key, passed in (
            ("warning", f"warning: {AMBIGUITY}" in compilation.stderr),
            ("strict", rejected.returncode != 0 and f"error: {AMBIGUITY}" in rejected.stderr),
            ("initializer-report", initializer_reports ==
                {"initial16", "initial32", "initial64", "initial_float", "initial_double"}),
        ):
            print(f"boundary/{key}: {'PASS' if passed else 'FAIL'}")
            failed |= not passed
        for key, expected in EXPECTED_BOUNDARIES.items():
            observed = actual.get(key)
            print(f"boundary/{key}: expected={expected} observed={observed}")
            failed |= observed != expected
        for detail, passed in check_diagnostics(args.opt, work, plugin).items():
            print(f"diagnostics/{detail}: {'PASS' if passed else 'FAIL'}")
            failed |= not passed
        print(f"record/expected: {EXPECTED_RECORD.hex()}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
