"""python hurt/programs.py NETLIST.v CELLS.lib WORK TAPES [--jobs 4] [--slow]: do our real programs run on the parts that are said to be good?

After breaks.py with the same WORK. Plays the tapes of tape.py into the same broken chips and compares the pins that the program needs, on
every clock, and every bit that its host reads. A promise is kept if the program needs only parts that `parts.good` calls good, and runs."""

import argparse
import glob
import json
import os
import re
from collections import Counter

import conftest  # noqa: F401
import faults as F
from breaks import chip
from parts import good


def pins(needs):
    """uo in the low byte, uio in the high one"""
    p = [int(n[1:]) for n in needs if n[0] == "P" and int(n[1:]) < 14]
    return sum(1 << (n + 8 if n < 8 else n - 8) for n in p) | ("M" in needs) << 6


def main():
    a = argparse.ArgumentParser()
    for x in ("netlist", "cells", "work", "tapes"):
        a.add_argument(x)
    a.add_argument("--jobs", type=int, default=os.cpu_count())
    a.add_argument("--slow", action="store_true", help="as with breaks.py")
    a = a.parse_args()
    exe, _ = chip(a.netlist, a.cells, a.work, a.slow)
    broken = {(net, value): [frozenset(w) for w in wrong] for net, value, wrong in json.load(open(os.path.join(a.work, "answers.json")))}
    left, total, lies = {f: good(w)[0] for f, w in broken.items()}, Counter(), []
    for path in sorted(glob.glob(os.path.join(a.tapes, "*.json"))):
        tape = json.load(open(path))
        needs, here = set(tape["needs"]), Counter()
        try:
            seen = F.play(exe, path[:-5] + ".vec", list(broken), a.work, a.jobs, 0, pins(needs) or 1 << 15)
        except RuntimeError as e:
            print(tape["test"], re.sub(r".*: ", "", str(e)).strip(), flush=True)
            continue
        for net, value, *when in seen:
            f, runs = (net, value), max(when) < 0
            kind = "whole" if not broken[f] else "hurt"
            here[kind, "promised" if needs <= left[f] else "refused", "runs" if runs else "fails"] += 1
            if needs <= left[f] and not runs:
                lies.append((net, value, tape["test"], sorted(map(sorted, broken[f]))[:3]))
        total += here
        print(tape["test"], " ".join(sorted(needs)), tape["clocks"], *(f"{' '.join(k)} {n}" + "," for k, n in sorted(here.items())), flush=True)
    for k, n in sorted(total.items()):
        print(n, *k)
    print(len({x[:2] for x in lies}), "chips broke a promise")
    json.dump(lies, open(os.path.join(a.work, "lies.json"), "w"))


if __name__ == "__main__":
    main()
