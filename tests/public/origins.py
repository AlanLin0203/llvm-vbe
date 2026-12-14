"""LLVM 14 local-pointer and packed-array regression tests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HEADER = '''
target datalayout = "e-m:e-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-pc-linux-gnu"
@wire = global i16 0
@host = global i16 0
@peer = global i16 0
declare void @escape(i16**)
declare void @llvm.memcpy.p0i8.p0i8.i64(i8*, i8*, i64, i1 immarg)
'''
ARR = '''
%struct.Pair = type <{ i8, i16 }>
@array = global [2 x %struct.Pair] zeroinitializer
declare i32 @putchar(i32)
define i32 @main() {
  %combined = getelementptr [2 x %struct.Pair], [2 x %struct.Pair]* @array, i64 0, i64 1, i32 1
  %item = getelementptr [2 x %struct.Pair], [2 x %struct.Pair]* @array, i64 0, i64 1
  %split = getelementptr %struct.Pair, %struct.Pair* %item, i64 0, i32 1
  store i16 4660, i16* %WRITE, align 1
  %a = bitcast i16* %WRITE to i8*
  %b = getelementptr i8, i8* %a, i64 1
  %x = load i8, i8* %a
  %y = load i8, i8* %b
  %u = zext i8 %x to i32
  %v = zext i8 %y to i32
  call i32 @putchar(i32 %u)
  call i32 @putchar(i32 %v)
  %t = load i16, i16* %READ, align 1
  %z = zext i16 %t to i32
  %h = lshr i32 %z, 8
  call i32 @putchar(i32 %h)
  call i32 @putchar(i32 %z)
  ret i32 0
}
'''
OPS = {
    "load": "%val = load i16, i16* %ptr",
    "store": "store i16 4660, i16* %ptr",
    "copy": """%dst = bitcast i16* %ptr to i8*
  %src = bitcast i16* @peer to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dst, i8* %src, i64 2, i1 false)"""
}


def transform(ir, rules, strict):
    config.write_text(rules)
    return subprocess.run(["opt-14", "-load-pass-plugin", sys.argv[1],
                           "-passes=vbe", "-verify-each", "-S", "-o", "-"],
                          input=HEADER + ir, text=True, capture_output=True,
                          env=dict(os.environ, VBE_REGIONS=str(config),
                                   VBE_STRICT=str(strict), VBE_REPORT="0"))


def pointer(kind, op):
    modify = "call void @escape(i16** %slot)" if kind == "escape" else ""
    qualifier = "volatile " if kind in ("volatile", "join") else ""
    name = "temp" if kind == "join" else "ptr"
    join = "%ptr = select i1 %c, i16* @wire, i16* %temp" if kind == "join" else ""
    return f"""define void @test(i1 %c) {{
  %slot = alloca i16*
  store i16* @wire, i16** %slot
  {modify}
  %{name} = load {qualifier}i16*, i16** %slot
  {join}
  {OPS[op]}
  ret void
}}"""


def check():
    diag = "unresolved local pointer origin"
    for default in ["little", "big"]:
        rules = f"default {default}\nglobal wire\nglobal peer\nlittle host\n"
        for kind in ["escape", "join", "volatile", "known"]:
            for op in OPS:
                src = pointer(kind, op)
                warn = transform(src, rules, 0)
                strict = transform(src, rules, 1)
                if kind == "known":
                    ok = (not warn.returncode and not strict.returncode and
                          (("@llvm.bswap.i16" in strict.stdout) == (op != "copy")) and
                          not strict.stderr)
                else:
                    ok = (not warn.returncode and diag in warn.stderr and
                          "@llvm.bswap.i16" not in warn.stdout and
                          OPS[op].splitlines()[-1].strip() in warn.stdout and
                          strict.returncode and diag in strict.stderr)
                print(default, kind, op, "PASS" if ok else "FAIL")
                yield ok
        for write, read in [("combined", "split"), ("split", "combined")]:
            for exception in ["", "little-type-exact struct.Pair\n"]:
                src = ARR.replace("WRITE", write).replace("READ", read)
                result = transform(src, rules + exception, 1)
                if result.returncode:
                    raise RuntimeError(result.stderr)
                actual = subprocess.check_output(["lli-14", "-"], input=result.stdout.encode())
                expected = bytes.fromhex("34121234" if exception else "12341234")
                print(default, write, read, actual.hex(), "expected", expected.hex())
                yield actual == expected


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        config = Path(temp) / "rules"
        cases = list(check())
        print(f"{sum(map(bool, cases))}/{len(cases)} checks passed")
        if not all(cases):
            sys.exit(1)
