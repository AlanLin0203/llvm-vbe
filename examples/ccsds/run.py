#!/usr/bin/env python3
"""Check a CCSDS primary-header application against Python network-order bytes."""

import argparse
import itertools
import os
from pathlib import Path
import struct
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
HEADER = struct.Struct(">HHH")
LEVELS = ("-O0", "-O1", "-O2", "-O3")


def cases():
    for apid, count, size in itertools.product(
        (1, 0x102, 2046), (0, 0x102, 16383), (1, 2, 256, 257, 65536)
    ):
        payload = bytes(range(256)) * (size // 256) + bytes(range(size % 256))
        packet = HEADER.pack(apid, 0xc000 | count, size - 1) + payload
        next_header = HEADER.pack(apid, 0xc000 | ((count + 1) % 16384), size - 1)
        expected = f"{apid} {count} {size}\n".encode() + next_header + payload
        yield packet, expected

    for header in ((0x2001, 0xc000, 0), (0x0801, 0xc000, 0),
                   (0x7ff, 0xc000, 0), (1, 0x4000, 0)):
        yield HEADER.pack(*header) + b"A", None
    valid = HEADER.pack(1, 0xc000, 0)
    for packet in (valid[:5], valid, valid + b"AB", HEADER.pack(1, 0xc000, 1) + b"A"):
        yield packet, None


def compile_packet(compiler, flags, output, env):
    subprocess.run([compiler, *flags, "-std=c11", str(HERE / "packet.c"),
                    "-o", str(output)], env=env, check=True)


def check(command, fixtures):
    for index, (packet, expected) in enumerate(fixtures, 1):
        run = subprocess.run(command, input=packet, capture_output=True, timeout=10)
        if expected is None:
            matches = run.returncode == 2 and not run.stdout
        else:
            matches = run.returncode == 0 and run.stdout == expected
        if not matches or run.stderr:
            raise RuntimeError(f"{command[0]}: unexpected result on packet {index}: {run.stderr!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument("--clang", default="clang-14")
    parser.add_argument("--cross-cc")
    parser.add_argument("--qemu")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--opt-level", choices=LEVELS)
    args = parser.parse_args()
    if bool(args.cross_cc) != bool(args.qemu):
        parser.error("--cross-cc and --qemu must be supplied together")

    fixtures = list(cases())
    accepted = sum(expected is not None for _, expected in fixtures)
    rejected = len(fixtures) - accepted
    env = dict(os.environ, VBE_STRICT="1", VBE_REPORT="0",
               VBE_REGIONS=str(HERE / "packet.regions"))

    with tempfile.TemporaryDirectory(prefix="vbe-ccsds-") as work:
        executable = Path(work) / "packet"
        for level in (args.opt_level,) if args.opt_level else LEVELS:
            flags = [level, "-fno-lto", f"-fpass-plugin={args.plugin}"]
            if level == "-O0":
                flags += ["-Xclang", "-disable-O0-optnone"]
            if args.sanitize:
                flags += ["-g", "-fsanitize=address,undefined",
                          "-fno-sanitize-recover=all", "-no-pie"]
            compile_packet(args.clang, flags, executable, env)
            check([executable], fixtures)
            suffix = " with ASan/UBSan" if args.sanitize else ""
            print(f"{level}: VBE{suffix} accepted {accepted}/{accepted} expected packets "
                  f"and rejected {rejected}/{rejected} malformed or unsupported inputs")
            if args.cross_cc:
                compile_packet(args.cross_cc, [level, "-static"], executable, env)
                check([args.qemu, executable], fixtures)
                print(f"{level}: big-endian QEMU reference matched {len(fixtures)}/{len(fixtures)} cases")


if __name__ == "__main__":
    main()
