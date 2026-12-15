"""Compare pointee bytes and decoded values for direct and loaded pointers."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

DIAG = "unresolved pointer load outside a single local slot"
MODULE = """
target datalayout = "e-m:e-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-pc-linux-gnu"
@wire = global i16 4660
@host = global i16 4660
@ptr = global i16* @TARGET
declare i32 @putchar(i32)
define i32 @main() {
  %left = alloca i16*
  %right = alloca i16*
  store i16* @wire, i16** %left
  store i16* @host, i16** %right
  %slot = select i1 CHOICE, i16** %left, i16** %right
  %p = load i16*, i16** ORIGIN
  %a = bitcast i16* @TARGET to i8*
  %b = getelementptr i8, i8* %a, i64 1
  %x = load i8, i8* %a
  %y = load i8, i8* %b
  %u = zext i8 %x to i32
  %v = zext i8 %y to i32
  call i32 @putchar(i32 %u)
  call i32 @putchar(i32 %v)
  %raw = load i16, i16* ACCESS
  %n = zext i16 %raw to i32
  %high = lshr i32 %n, 8
  call i32 @putchar(i32 %high)
  call i32 @putchar(i32 %n)
  store i16 22136, i16* ACCESS
  %s = load i8, i8* %a
  %t = load i8, i8* %b
  %i = zext i8 %s to i32
  %j = zext i8 %t to i32
  call i32 @putchar(i32 %i)
  call i32 @putchar(i32 %j)
  ret i32 0
}
"""


def cases(config, default):
    for target in ("wire", "host"):
        big = target == "wire"
        config.write_text(f"default {default}\nglobal wire\nlittle host\n")
        for origin in ("direct", "single", "global", "select"):
            slot = {"global": "@ptr", "single": "%left" if big else "%right"}.get(origin, "%slot")
            ir = MODULE.replace("TARGET", target).replace("CHOICE", str(big).lower())
            ir = ir.replace("ORIGIN", slot).replace("ACCESS", "@" + target if origin == "direct" else "%p")
            uncertain = origin in ("global", "select")
            for strict in (0, 1):
                build = subprocess.run(["opt-14", "-load-pass-plugin", sys.argv[1],
                                        "-passes=vbe", "-verify-each", "-S", "-o", "-"],
                                       input=ir, text=True, capture_output=True,
                                       env=dict(os.environ, VBE_REGIONS=str(config),
                                                VBE_STRICT=str(strict), VBE_REPORT="0"))
                ok = bool(build.returncode) == (uncertain and strict)
                ok &= DIAG in build.stderr if uncertain else not build.stderr
                result = "rejected"
                if not build.returncode:
                    result = subprocess.check_output(
                        ["lli-14", "-"], input=build.stdout.encode()).hex()
                    if uncertain:
                        ok &= build.stderr.count(DIAG) == 2
                    assumed_big = default == "big" if uncertain else big
                    expected = ("1234" if big else "3412")
                    expected += ("1234" if assumed_big == big else "3412")
                    expected += ("5678" if assumed_big else "7856")
                    ok &= result == expected
                print(default, target, origin, "strict" if strict else "warn", result,
                      "PASS" if ok else "FAIL")
                yield ok


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        results = [ok for order in ("little", "big")
                   for ok in cases(Path(tmp) / "rules", order)]
        print(f"{sum(results)}/{len(results)} checks passed")
        if not all(results):
            sys.exit(1)
