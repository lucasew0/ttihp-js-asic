"""python guard/accidents.py crowd|cable N [--off] [--seed S]: a bit of the byte-engine turns over while it works (the needle of idea 57), and nobody helps: no computer beside the chip.
With the fence and the watchdog the program finds its way back by itself. `--off`: the same accidents without them. What the words mean: bruise/study.py"""

import argparse
import collections
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../bruise")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import flip  # noqa: E402
from lib.board import R  # noqa: E402

LOW, HIGH = R.glob(0xB6), R.glob(0xB7)
BANK, DOG, SLEEP = 1 << 9, 1 << 10, 1 << 11
OLD_LOOP, NEW_LOOP = "loop:   in   r1, TIMER\n", "loop:   out  r0, 0xB6                 ; a sign of life for the watchdog\n        in   r1, TIMER\n"


def bench(what, on):
    """The bench of idea 57 with its chip guarded, at the point from which every trial starts"""
    if what == "crowd":                                         # its program and tables of the bus end at 0x80, it sleeps between the bytes of a message
        import crowd_run
        b = crowd_run.Bench()
        if on:
            b.b.write(LOW, crowd_run.C.DEVICES | BANK | DOG | SLEEP)
            b.begin, b.n = b.b.sim.snapshot(), b.b.n
        return b
    import cable_run
    change = ((OLD_LOOP, NEW_LOOP),)
    b = cable_run.Bench(0, change=change)
    if on:
        a = b.link.a
        a.write(HIGH, 512 - cable_run.L.image(0, change=change)[2]["main"])
        a.write(LOW, 1 | BANK | DOG)
        b.begin = b.link.sim.snapshot(), b.link.n
    return b


def spots():
    return [(n, b) for n, w in flip.SPOTS for b in range(w) if n.startswith(("u_be.", "be_"))]


def draw(seed, n, late):
    r = random.Random(f"accidents {seed}")
    return [(*r.choice(spots()), r.randrange(late)) for _ in range(n)]


def one(job):
    return job, here.trial(*job)


def study(what, on, n, seed=0, jobs=4):
    global here
    here = bench(what, on)                                      # once; the workers begin with a copy
    with multiprocessing.get_context("fork").Pool(jobs) as pool:
        return pool.map(one, draw(seed, n, 5000 if what == "cable" else 20000), chunksize=4)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("cable", "crowd"))
    p.add_argument("n", type=int)
    p.add_argument("--off", action="store_true")
    p.add_argument("--seed", default="0")
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    res = study(a.what, not a.off, a.n, a.seed, a.jobs)
    n = collections.Counter(r[0] for _, r in res)
    print(f"{a.what}, {'without' if a.off else 'with'} fence and watchdog:", *(f"{n[k]} {k}" for k in ("right", "healed", "dead", "wrong")))
    for j, r in res:
        if r[0] in ("dead", "wrong"):
            print("  ", *j, *r)
