"""python habits/late.py [SEED 0 4]: the last real mistake of the USB adapter (idea 95). The program looked at the device twice between two bytes, and in a few moments of a few
devices that made it read a checksum too late. Here is that program again; what does the list say?
With SEED: a few fresh devices, before and after the repair, and how many clocks were left in the runs that were right"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import faults  # noqa: E402
import adapter  # noqa: E402
from trials import device  # noqa: E402

LINE = "data:   ldi  r4, BUF+1\n"


def moments(old, step=1500):
    """Every moment at which the device may begin while the computer reads a descriptor"""
    keep = adapter.image.__defaults__
    if old:
        assert adapter.PROGRAM.count(LINE) == 1
        program = adapter.PROGRAM.replace(LINE, LINE + "        jal  r6, drain\n")
        adapter.image.__defaults__ = (program,)                 # (the computer's side asks for the places of this program)
    try:
        runs = faults.Runs("late", program=adapter.image.__defaults__[0], p=device("moment", "h95", 8))
        runs.plans = [("read", t, t) for t in range(-15_000, 480_000, step)]
        return (*faults.explain(runs), adapter.image()[1], runs.eye)
    finally:
        adapter.image.__defaults__ = keep


def name(names, i):
    first = names["packet"]
    n, at = max(((n, a) for n, a in names.items() if first <= a <= i + first), key=lambda x: x[1])
    return f"{n}+{i + first - at}"


def spare(seed, i, old, n=100):
    """(device, wrong runs of n, fewest clocks to spare in the RIGHT runs when the program waits for the second byte of a checksum)"""
    r, keep = random.Random(f"spare/{seed}/{i}"), adapter.image.__defaults__
    if old:
        adapter.image.__defaults__ = (adapter.PROGRAM.replace(LINE, LINE + "        jal  r6, drain\n"),)
    try:
        p = device("moment", seed, i)
        runs = faults.Runs(f"{seed}/{i}", program=adapter.image.__defaults__[0], p=p, n=0)
        place = adapter.image()[1]["data"] - adapter.image()[1]["packet"] + (7 if old else 6)
        runs.eye.waits()
        wrong, least = 0, 65535
        for _ in range(n):
            bad = runs.one("read", r.uniform(-15_000, 480_000), r.random())
            wrong += bool(bad)
            for (_, back), (_, _, lo, _) in runs.eye.waits().items():
                if back == place and not bad:
                    least = min(least, lo)
        return p, wrong, least
    finally:
        adapter.image.__defaults__ = keep


if __name__ == "__main__" and len(sys.argv) > 3:
    for i in range(int(sys.argv[2]), int(sys.argv[3])):
        for old in (True, False):
            p, wrong, least = spare(sys.argv[1], i, old)
            print(p.name, p.family, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns,", "before the repair:" if old else "after it:", wrong, "of 100 wrong, in the right ones", least, "clocks to spare", flush=True)
elif __name__ == "__main__":
    for old in (True, False):
        good, bad, _, alarms, names, eye = moments(old)
        print("before the repair:" if old else "after it:", len(good), "right", len(bad), "wrong")
        for (i, back), (n, never, lo, hi) in sorted(eye.waits().items()):
            print(f"    {name(names, i):10} back to {name(names, back):10} waits {lo} to {hi} clocks, {never} of {n} times not at all")
        for a in alarms:
            print("   ", [(name(names, place), kind, hex(value), hex(other)) for _, place, kind, value, other in a[:5]])
