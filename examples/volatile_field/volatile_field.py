#!/usr/bin/env python3
"""Run a complete u16 byte oracle on isolated host memory objects."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

SOURCE = Path(__file__).with_suffix(".c")
DIAG = "selected volatile or atomic access left unchanged"
N = 1 << 16
ORDER = [x.to_bytes(2, "big") for x in range(N)]


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def inspect(command, reversed_fields):
    data = subprocess.check_output(command)
    require(len(data) == 6 * N, "truncated output")
    errors = [0, 0, 0]
    for i, target in enumerate(ORDER):
        for j in range(3):
            start = 6 * i + 2 * j
            actual = data[start:start + 2]
            if actual != (target[::-1] if j in reversed_fields else target):
                raise ValueError(f"unexpected bytes at value {i}, field {j}")
            errors[j] += actual != target
    return errors


def run(args, tmp):
    rules, binary = tmp / "rules", tmp / "test"
    general = "default little\nglobal ordinary\nglobal length\n"
    env = dict(os.environ, VBE_REGIONS=str(rules), VBE_REPORT="0")
    print("level variant ordinary_store_errors volatile_store_errors volatile_load_errors")
    for level in ("-O0", "-O1", "-O2", "-O3"):
        common = [args.clang, "-std=c11", level, "-fno-lto"]
        if level == "-O0":
            common += ["-Xclang", "-disable-O0-optnone"]
        for mode in ("plain", "warn", "strict", "explicit"):
            env["VBE_STRICT"] = str(int(mode in ("strict", "explicit")))
            flags = common.copy()
            if mode != "plain":
                flags.append(f"-fpass-plugin={args.plugin.resolve()}")
            if mode == "explicit":
                flags.append("-DEXPLICIT_LENGTH")
            rules.write_text(general if mode != "explicit" else general.replace("global length", "little length"))
            build = subprocess.run([*flags, str(SOURCE), "-o", str(binary)], env=env,
                                   text=True, capture_output=True)
            if mode == "strict":
                require(build.returncode != 0 and DIAG in build.stderr, "missing strict diagnostic")
                print(level, mode, "rejected for selected volatile access")
                continue
            require(build.returncode == 0, build.stderr)
            require((DIAG in build.stderr) == (mode == "warn"), build.stderr)
            ir = subprocess.check_output([*flags, "-S", "-emit-llvm", str(SOURCE), "-o", "-"],
                                         env=env, stderr=subprocess.PIPE, text=True)
            for op in ("load", "store"):
                require(len(re.findall(op + r" volatile i16\b", ir)) == 1, "unexpected wide volatile IR")
            backwards = {"plain": (0, 1, 2), "warn": (1, 2), "explicit": ()}[mode]
            print(level, mode, *inspect([str(binary)], backwards))
        if args.cross_cc:
            subprocess.run([args.cross_cc, level, "-std=c11", "-static", str(SOURCE),
                            "-o", str(binary)], check=True)
            print(level, "qemu-be", *inspect([args.qemu, str(binary)], ()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path)
    parser.add_argument("--clang", default="clang-14")
    parser.add_argument("--cross-cc")
    parser.add_argument("--qemu")
    args = parser.parse_args()
    if bool(args.cross_cc) != bool(args.qemu):
        parser.error("supply both --cross-cc and --qemu")
    with tempfile.TemporaryDirectory() as directory:
        run(args, Path(directory))
