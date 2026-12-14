#!/usr/bin/env bash
# Run from the repository root with the path to an LLVM 14 plugin.
set -euo pipefail
p=$(realpath -e -- "${1:-build/VBE.so}")
demo=$(mktemp -d /tmp/vbe-layout.XXXXXXXX)
trap 'rm -r -- "$demo"' EXIT
cp -R "examples/telemetry/." "$demo"
sed -i 's/uint16_t accepted;/uint32_t accepted;/' "$demo/wire.c"
sed -i 's/REPLY_BYTES = 28/REPLY_BYTES = 30/' "$demo/telemetry.h"
sed -i 's/>HHBBHHIfd/>HHBBIHIfd/' "$demo/run.py"
export VBE_STRICT=1
for opt in -O0 -O1 -O2 -O3; do
    if python3 "$demo/run.py" "$p" --opt-level="$opt" >"$demo/stale.txt" 2>&1; then
        echo "Stale manual conversion unexpectedly passed $opt" >&2
        exit 1
    fi
    grep -F 'VBE matched 110/110 replies of 30 bytes' "$demo/stale.txt"
    grep -E 'Manual x86.*reply 2' "$demo/stale.txt"
done
sed -i 's/wire_u16(state.accepted)/wire_u32(state.accepted)/' "$demo/wire.c"
python3 "$demo/run.py" "$p"
