#!/bin/sh
# run_all.sh SEED FIRST LAST: my judge on the chip, every scenario, one run after another; a line for each round
cd "$(dirname "$0")"
for i in $(seq "$2" "$3"); do python3 bench.py mytest.py solution.py --runs 1 --first "$i" --seed "$1" 2>&1 | sed "s/^/$1 $i: /"; done
