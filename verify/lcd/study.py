"""python lcd/study.py SEED COUNT: texts made up by chance, at the speeds of ordinary devices, read from the glass of the strict display"""

import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import display                                                  # noqa: E402
from expect import glass                                        # noqa: E402
from strict import Display                                      # noqa: E402

READY = round(60e6 * 0.058)                                     # the start-up is over, in clocks
LETTERS = [chr(c) for c in range(32, 126)]                      # what the display's own letters show


def read(said, baud, gap=0, at=READY, **change):
    """-> (what stands on the glass, the display's complaints)"""
    b = display.start(baud, **change)
    zero, d = b.n, Display()
    edges, end = display.uart(said, zero + at, baud, gap)                 # and 10 ms to show what waits
    for t, rs, e, x in display.watch(b, edges, end + 600000):
        d.wires(t - zero * 50 / 3, rs, e, x)
    return d.glass(), d.wrong


def one(job):
    seed, i, baud = job
    r = random.Random(f"{seed}/{i}")
    text = "".join("".join(r.choices(LETTERS, k=r.choice((0, 3, 9, 15, 16, 17, 30)))) + r.choice(("\n", "\r\n")) for _ in range(r.randint(1, 5)))
    text += "".join(r.choices(LETTERS, k=r.randint(1, 16)))
    got, wrong = read(text, baud, r.choice((0, 0, r.random() * 20)))
    return baud, got == glass(text), wrong, text


if __name__ == "__main__":
    seed, count = sys.argv[1], int(sys.argv[2])
    with multiprocessing.Pool() as pool:
        for baud in (9600, 19200, 38400, 57600, 115200):
            rows = pool.map(one, [(f"{seed}{baud}", i, baud) for i in range(count)], chunksize=1)
            print(f"{baud} baud: {sum(x[1] for x in rows)} of {count} texts right, {sum(bool(x[2]) for x in rows)} with a complaint of the display")
