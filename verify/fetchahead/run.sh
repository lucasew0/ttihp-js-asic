#!/bin/sh
# run.sh OLD_SRC [NEW_SRC] [SEEDS] [PROGRAMS] [CLOCKS] [slow]: the byte-engine that fetches ahead against the one it replaces
set -e
here=$(cd "$(dirname "$0")" && pwd); old=$1; new=${2:-$here/../../src}; d=$(mktemp -d)
sed 's/module braavos_byte_engine/module old_byte_engine/' "$old/braavos_byte_engine.v" > "$d/old.v"
cp "$new/braavos_byte_engine.v" "$here/pair.v" "$here/pair.cpp" "$d"
cd "$d"
verilator -Wno-fatal -Wno-lint --cc --exe --build -O3 -CFLAGS -O2 --top-module pair pair.v old.v braavos_byte_engine.v pair.cpp > log 2>&1 || { tail -20 log; exit 1; }
seq 1 "${3:-4}" | xargs -P 4 -I{} ./obj_dir/Vpair {} "${4:-400}" "${5:-4000}" $6
