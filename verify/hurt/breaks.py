"""python hurt/breaks.py NETLIST.v CELLS.lib WORK [--count 4088] [--seed 1] [--rounds 4] [--slow]: is the verdict of parts.py right?

Breaks one gate at a time in the finished netlist (../silicon/faults.py: a cell output stuck at 0 or 1, 512 chips at once), asks all the
questions and writes WORK/answers.json: which answers were wrong, by the parts they need. --slow: outputs that change a whole clock too late instead. Needs a processor with AVX-512."""

import argparse
import json
import os
import pickle
import random
import subprocess
import sys

import conftest  # noqa: F401
import faults as F
import parts
from record import Recorder

SHARES = 16


def record(work, share, rounds):
    """The wires of one share of the checks, and what its kinds of answers need"""
    needs = []

    class Tagged(Recorder):
        def __setattr__(self, name, value):
            if name == "kind" and value is not None:
                if value not in needs:
                    needs.append(value)
                value = needs.index(value) + 1
            super().__setattr__(name, value)
    b = Tagged()
    parts.go(b, lambda *_: None, rounds=rounds, share=slice(share, None, SHARES))
    assert len(needs) < 128
    with open(os.path.join(work, f"share{share}.vec"), "wb") as f:
        f.write(b.out)
    with open(os.path.join(work, f"share{share}.json"), "w") as f:
        json.dump([sorted(n) for n in needs], f)


def chip(netlist, cells, work, slow=False):
    """(the program that breaks gates, the places where it can), kept in WORK"""
    kept = os.path.join(work, "sites.pkl")
    exe = os.path.join(work, "slow" if slow else "faults")
    if not os.path.exists(kept) or not os.path.exists(exe):
        circuit = F.Circuit(F.netlist(netlist, cells, work), F.cells(cells))
        F.build(circuit, work, slow)
        with open(kept, "wb") as f:
            pickle.dump([(net, value) for net in circuit.sites() for value in (0, 1)], f)
    return exe, pickle.load(open(kept, "rb"))


def main():
    a = argparse.ArgumentParser()
    for x in ("netlist", "cells", "work"):
        a.add_argument(x)
    a.add_argument("--count", type=int, default=4088)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--rounds", type=int, default=4)
    a.add_argument("--jobs", type=int, default=os.cpu_count())
    a.add_argument("--slow", action="store_true")
    a.add_argument("--share", type=int)
    a = a.parse_args()
    if a.share is not None:
        return record(a.work, a.share, a.rounds)
    os.makedirs(a.work, exist_ok=True)
    exe, sites = chip(a.netlist, a.cells, a.work, a.slow)
    for k in range(0, SHARES, a.jobs):
        for p in [subprocess.Popen([sys.executable, *sys.argv, "--share", str(s)]) for s in range(k, min(k + a.jobs, SHARES))]:
            assert p.wait() == 0
    sample = random.Random(a.seed).sample(sites, min(a.count, len(sites)))
    wrong, clocks = {f: set() for f in sample}, 0
    for k in range(SHARES):
        path = os.path.join(a.work, f"share{k}")
        clocks += os.path.getsize(path + ".vec") // 6
        needs = json.load(open(path + ".json"))
        for net, value, _, *when in F.play(exe, path + ".vec", sample, a.work, a.jobs):
            wrong[net, value] |= {tuple(n) for n, t in zip(needs, when) if t >= 0}
        print(f"share {k}: {sum(map(bool, wrong.values()))} of {len(sample)} broken chips noticed, {clocks} clocks", flush=True)
    with open(os.path.join(a.work, "answers.json"), "w") as f:
        json.dump([[*f_, sorted(w)] for f_, w in wrong.items()], f)


if __name__ == "__main__":
    main()
