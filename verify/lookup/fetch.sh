#!/bin/sh
# PicoRV32 and its flash controller (Claire Xenia Wolf, ISC licence) from PyPI; not copied into this repository.
# The program needs a compiler: apt install gcc-riscv64-unknown-elf
set -e
cd "$(dirname "$0")" && [ -d ip ] && exit 0
mkdir -p ip.new && python3 -m pip download -q --no-deps -d ip.new pythondata-cpu-picorv32==1.0.post218
python3 -I -m zipfile -e ip.new/*.whl ip.new && mv ip.new ip
