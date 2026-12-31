"""python guard/fence_bits.py [JOBS]: every bit of the fence's and the watchdog's own registers turns over once, at three moments, while the byte-engine plays 12 I2C devices.
Can the thing that protects the program be what kills it?"""
import collections
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import accidents  # noqa: E402
from lib.board import R  # noqa: E402

REGS = [("low", 9), ("high", 9), ("bank_shut", 1), ("dog", 1), ("dog_sleep", 1), ("lost", 1), ("barked", 1), ("refused", 1), ("even", 1), ("even_high", 1)]


def one(job):
    r = accidents.here.trial(*job)
    return job, r, hex(accidents.here.b.read(R.glob(0xB6)))


if __name__ == "__main__":
    accidents.here = accidents.bench("crowd", True)
    r = random.Random("fence bits")
    jobs = [(n, b, r.randrange(20000)) for n, w in REGS for b in range(w) for _ in range(3)]
    with multiprocessing.get_context("fork").Pool(int((sys.argv + ["3"])[1])) as pool:
        out = pool.map(one, jobs, chunksize=2)
    print(collections.Counter(x[1][0] for x in out))
    for j, t, g in out:
        if t[0] != "right":
            print(*j, *t, g)
