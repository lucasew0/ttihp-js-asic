"""python kin/copies.py born SEED FROM TO     a ring of three, each chip loaded by the one before: made-up protocols, answers of all three
python kin/copies.py clocks SEED FROM TO   the same, the second chip's clock 0.2 % slower and the third's 0.4 %
python kin/copies.py fast SEED FROM TO     the same with pulses of 40 to 150 ns
python kin/copies.py swap SEED FROM TO     two of three chips are swapped for blank ones at the same moment, then chips are pulled out while they talk"""

import os
import random
import sys

from row import Row, pair


# A blank chip with random bits in it (POWERUP, and every real one) is taken for a living one at the first look, and loaded a round later
SLOW = 2 if "POWERUP" in os.environ else 1


def answers(b, r, n=1):
    return [[v for v in b.talk(range(b.count), r).values()] for _ in range(n)]


def born(seed, i, messages=4, slowest=1000, skip=0):
    """Complaints for each chip, one for each message"""
    r = random.Random(f"born {seed} {i}")
    b = Row(3, pair(seed, i, slowest), skip=skip)
    b.load()
    b.clock(600000 * SLOW)
    b.sim.closed = 1
    out = []
    for _ in range(messages):
        b.clock(r.randrange(20000, 150000))
        out += answers(b, r)
    return b, list(zip(*out))


def swap(seed, i):
    """(clocks until the ring was well again, wrong answers of chips that nobody had touched)"""
    b, before = born(seed, i, 6)
    if any(any(x) for x in before):
        return None                     # at the limit of the strict judge even without us
    r, full = random.Random(f"swap {seed} {i}"), 7
    keep = r.randrange(3)
    start, b.sim.rst_n = b.n, 1 << keep
    b.clock(1000)
    b.sim.rst_n = full
    others, well, when = 0, 0, None
    while well < 3 and b.n - start < 3000000:
        b.clock(r.randrange(20000, 60000))
        a = answers(b, r)[0]
        others += a[keep] is not None
        well, when = (0, None) if any(a) else (well + 1, when or b.n)
    return (when - start if when else None), others


if __name__ == "__main__":
    what, seed, a, z = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    for i in range(a, z):
        if what == "swap":
            print(i, swap(seed, i), flush=True)
        else:
            b, out = born(seed, i, slowest=150 if what == "fast" else 1000, skip=500 if what == "clocks" else 0)
            print(i, b.hear.family, b.say.family, "right" if not any(any(x) for x in out) else out, flush=True)
