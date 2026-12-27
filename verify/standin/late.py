"""python standin/late.py --mix LGT: does the late flag tell which answers of the stand-in were too late?

Every answer is given at SCK speeds around the limit; the host then reads and clears LATE of the engine that answers.
Counts: [flag up, answer wrong], [up, right], [down, wrong], [down, right]."""
import argparse
import multiprocessing
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spi import R, draw, play  # noqa: E402

HALVES = (45, 36, 30, 21, 15, 11, 9, 8, 7, 6, 5, 4, 3)


def one(a):
    seed, mix, name = a
    d, n = draw(random.Random(f"{name} {seed}")), [0, 0, 0, 0]

    def after(b, right):
        up = b.read(R.eng(2, R.E_FLAGS)) >> 4 & 1
        b.write(R.eng(2, R.E_FLAGS), 1 << 4)
        n[2 * (1 - up) + right] += 1
    for h in HALVES:
        play(d, h, mix, False, seed, after=after)
    return n


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mix", default="LGT")
    p.add_argument("--seeds", type=int, default=10)
    p.add_argument("--name", default="late1")
    a = p.parse_args()
    with multiprocessing.Pool(2) as pool:
        rows = pool.map(one, [(s, a.mix, a.name) for s in range(1, a.seeds + 1)])
    print("flag up: wrong, right; down: wrong, right =", [sum(c) for c in zip(*rows)])
