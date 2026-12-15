#!/usr/bin/env bash
# Run from the repository root in the LLVM 14 build environment.
set -euo pipefail

build_dir=${1:-build}
cmake -S . -B "$build_dir" -DCMAKE_BUILD_TYPE=Release \
    -DLLVM_DIR="$(llvm-config-14 --cmakedir)"
cmake --build "$build_dir" --parallel
plugin="$(realpath "$build_dir")/VBE.so"

python3 tests/public/origins.py "$plugin"
python3 tests/public/trace_depth.py "$plugin"
python3 tests/public/pointer_containers.py "$plugin"
python3 examples/volatile_field/volatile_field.py "$plugin"

for opt in -O0 -O1 -O2 -O3; do
    python3 tests/public/run.py "$plugin" --opt-level="$opt"
done
VBE_REGIONS=/dev/null opt-14 -load-pass-plugin "$plugin" -passes=vbe \
    -verify-each -S tests/public/memcpy_alignment.ll \
    | FileCheck-14 tests/public/memcpy_alignment.ll
VBE_STRICT=1 python3 examples/telemetry/run.py "$plugin"
python3 examples/ccsds/run.py "$plugin"

ir_dir="$(mktemp -d)"
trap 'rm -r -- "$ir_dir"' EXIT

range_fixture=tests/public/memcpy_range.ll
VBE_REGIONS=/dev/null VBE_STRICT=0 opt-14 -load-pass-plugin "$plugin" \
    -passes=vbe -verify-each -S "$range_fixture" \
    >"$ir_dir/range.ll" 2>"$ir_dir/range.warn"
FileCheck-14 --check-prefix=IR "$range_fixture" <"$ir_dir/range.ll"
FileCheck-14 --check-prefix=WARN "$range_fixture" <"$ir_dir/range.warn"
if VBE_REGIONS=/dev/null VBE_STRICT=1 opt-14 -load-pass-plugin "$plugin" \
    -passes=vbe -disable-output "$range_fixture" 2>"$ir_dir/range.err"; then
    printf '%s\n' 'Strict mode accepted an out-of-range cross-order copy' >&2
    exit 1
fi
FileCheck-14 --check-prefix=ERR "$range_fixture" <"$ir_dir/range.err"

packed_fixture=tests/public/packed_initializer.ll
printf '%s\n' 'default little' >"$ir_dir/packed.regions"
VBE_REGIONS="$ir_dir/packed.regions" VBE_STRICT=0 opt-14 -load-pass-plugin "$plugin" \
    -passes=vbe -verify-each -S "$packed_fixture" \
    >"$ir_dir/packed.ll" 2>"$ir_dir/packed.warn"
FileCheck-14 --check-prefix=IR "$packed_fixture" <"$ir_dir/packed.ll"
FileCheck-14 --check-prefix=WARN --implicit-check-not='warning:' "$packed_fixture" <"$ir_dir/packed.warn"
if VBE_REGIONS="$ir_dir/packed.regions" VBE_STRICT=1 opt-14 -load-pass-plugin "$plugin" \
    -passes=vbe -disable-output "$packed_fixture" 2>"$ir_dir/packed.err"; then
    printf '%s\n' 'Strict mode accepted an unsupported nonzero packed initializer' >&2
    exit 1
fi
FileCheck-14 --check-prefix=ERR "$packed_fixture" <"$ir_dir/packed.err"
for exception in 'little packed_nonzero' 'little-type-exact struct.Packed'; do
    printf '%s\n' 'default little' "$exception" >"$ir_dir/packed.regions"
    VBE_REGIONS="$ir_dir/packed.regions" VBE_STRICT=1 opt-14 -load-pass-plugin "$plugin" \
        -passes=vbe -verify-each -S "$packed_fixture" \
        | FileCheck-14 --check-prefix=LITTLE "$packed_fixture"
done

# Inventory all public telemetry translation units before applying VBE.
telemetry_modules=()
for source in main wire engine; do
    module="$ir_dir/$source.ll"
    clang-14 -O0 -S -emit-llvm "examples/telemetry/$source.c" -o "$module"
    telemetry_modules+=("$module")
done
python3 tools/check_region_symbols.py --strict \
    examples/telemetry/telemetry.regions "${telemetry_modules[@]}"

cat >"$ir_dir/declarations.ll" <<'EOF'
@external_data = external global i32
@weak_data = extern_weak global i32
declare void @external_function()
EOF
printf '%s\n' 'global external_data' 'little weak_data' 'func external_function' \
    >"$ir_dir/declarations.regions"
if python3 tools/check_region_symbols.py --strict \
    "$ir_dir/declarations.regions" "$ir_dir/declarations.ll" >"$ir_dir/audit.log" 2>&1; then
    printf '%s\n' 'Declaration-only rules unexpectedly matched' >&2
    exit 1
fi
grep -F '3 unmatched' "$ir_dir/audit.log"

for unit in first second; do
    printf '%s\n' '@local_value = internal global i16 0' >"$ir_dir/$unit.ll"
done
echo 'global local_value' >"$ir_dir/ambiguous.regions"
if python3 tools/check_region_symbols.py --strict \
    "$ir_dir/ambiguous.regions" "$ir_dir/first.ll" "$ir_dir/second.ll" >"$ir_dir/audit.log" 2>&1; then
    printf '%s\n' 'Rule with multiple internal definitions unexpectedly passed' >&2
    exit 1
fi
grep -F '0 unmatched, 1 ambiguous' "$ir_dir/audit.log"
python3 tools/check_region_symbols.py --strict "$ir_dir/ambiguous.regions" "$ir_dir/first.ll"
