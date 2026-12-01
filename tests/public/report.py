#!/usr/bin/env python3
"""Summarize static transformations from one clean build with VBE_REPORT=1.

Redirect the build's stdout and stderr to the same file and build serially.
The input can be a full compiler log or just the extracted VBE report lines.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys


SITE_KINDS = ("load", "store", "memcpy", "initializer")
AMBIGUITY = "VBE: ambiguous byte order at a mixed-endian pointer access"


def summarize(lines):
    sites = Counter({kind: 0 for kind in SITE_KINDS})
    swaps = Counter({kind: 0 for kind in SITE_KINDS if kind != "initializer"})
    reasons = Counter()
    diagnostics = Counter({"warning": 0, "error": 0})
    locations = set()
    functions = set()
    initializers = set()
    for number, line in enumerate(lines, 1):
        if not line.startswith("VBE_REPORT\t"):
            for severity in diagnostics:
                if f"{severity}: {AMBIGUITY}" in line:
                    diagnostics[severity] += 1
            continue

        fields = line.rstrip("\r\n").split("\t")
        if len(fields) != 6 or fields[3] not in sites or not fields[4]:
            raise ValueError(f"line {number}: invalid VBE report record")
        _, translation_unit, symbol, kind, reason, count = fields
        if not count.isascii() or not count.isdecimal() or int(count) < 1:
            raise ValueError(f"line {number}: invalid VBE conversion count")
        count = int(count)
        if kind != "memcpy" and count != 1:
            raise ValueError(f"line {number}: {kind} must have a count of one")
        sites[kind] += 1
        reasons[f"{kind}:{reason}"] += 1
        locations.add(translation_unit)
        if kind == "initializer":
            initializers.add((translation_unit, symbol))
        else:
            swaps[kind] += count
            functions.add((translation_unit, symbol))

    if not locations:
        raise ValueError("no VBE report entries found; build with VBE_REPORT=1")

    return {
        "sites": dict(sites),
        "swap_operations": {**swaps, "total": sum(swaps.values())},
        "translation_units_with_transformations": len(locations),
        "functions_with_transformations": len(functions),
        "initialized_symbols": len(initializers),
        "site_reasons": dict(sorted(reasons.items())),
        "mixed_pointer_diagnostics": dict(diagnostics),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_log", nargs="?", type=Path, help="compiler log; defaults to stdin")
    args = parser.parse_args()
    try:
        if args.build_log is None:
            result = summarize(sys.stdin)
        else:
            with args.build_log.open(encoding="utf-8", errors="replace") as log:
                result = summarize(log)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
