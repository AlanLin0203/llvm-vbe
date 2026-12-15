"""Check the LLVM 14 local trace boundary with real bytes and decoded values."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

DIAG = "pointer origin trace limit exceeded"


def fixture(depth, join):
    body = []
    ptr = "@value"
    for i in range(depth):
        body.append(f"%g{i} = getelementptr i16, i16* {ptr}, i64 0")
        ptr = f"%g{i}"
    if join:
        body.append(f"%choice = select i1 true, i16* {ptr}, i16* @value")
        ptr = "%choice"
    return """
target datalayout = "e-m:e-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-pc-linux-gnu"
@value = global i16 4660
declare i32 @putchar(i32)
define i32 @main() {
  %a = bitcast i16* @value to i8*
  %b = getelementptr i8, i8* %a, i64 1
  %x = load i8, i8* %a
  %y = load i8, i8* %b
  %u = zext i8 %x to i32
  %v = zext i8 %y to i32
  call i32 @putchar(i32 %u)
  call i32 @putchar(i32 %v)
  """ + "\n  ".join(body) + f"""
  %raw = load i16, i16* {ptr}
  %n = zext i16 %raw to i32
  %high = lshr i32 %n, 8
  call i32 @putchar(i32 %high)
  call i32 @putchar(i32 %n)
  store i16 22136, i16* {ptr}
  %s = load i8, i8* %a
  %t = load i8, i8* %b
  %p = zext i8 %s to i32
  %q = zext i8 %t to i32
  call i32 @putchar(i32 %p)
  call i32 @putchar(i32 %q)
  ret i32 0
}}
"""


def trials(config):
    for big in (True, False):
        config.write_text("default little\nglobal value\n" if big else
                          "default big\nlittle value\n")
        for depth, join in ((0, False), (12, False), (13, False),
                            (11, True), (12, True), (40, False)):
            truncated = depth + int(join) > 12
            for strict in (0, 1):
                env = dict(os.environ, VBE_REGIONS=str(config), VBE_REPORT="0",
                           VBE_STRICT=str(strict))
                build = subprocess.run(["opt-14", "-load-pass-plugin", sys.argv[1],
                                        "-passes=vbe", "-verify-each", "-S", "-o", "-"],
                                       env=env, input=fixture(depth, join),
                                       text=True, capture_output=True)
                ok = bool(build.returncode) == (truncated and strict)
                if truncated:
                    ok &= DIAG in build.stderr
                else:
                    ok &= not build.stderr
                result = "rejected"
                if not build.returncode:
                    result = subprocess.check_output(
                        ["lli-14", "-"], input=build.stdout.encode()).hex()
                    if truncated:
                        ok &= build.stderr.count(DIAG) == 2
                    expected = ("123434127856" if truncated else "123412345678") if big else "341212347856"
                    ok &= result == expected
                print("big" if big else "little", depth, "join" if join else "direct",
                      "strict" if strict else "warn", result, "PASS" if ok else "FAIL")
                yield ok


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        results = list(trials(Path(tmp) / "rules"))
        print(f"{sum(results)}/{len(results)} checks passed")
        if not all(results):
            sys.exit(1)
