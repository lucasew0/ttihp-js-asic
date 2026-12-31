"""python aside/chaos.py SEED 0 20 (prints what is wrong, and in how many of so many samples both were running): 512 random words of memory, both byte-engines start somewhere in them, and
the host reads, writes, starts and stops at random. Verilog and
golden model side by side, pins and memory on every clock and at the end."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.board import R  # noqa: E402  (first: it sets the paths)
from design import FIXES, SEARCH  # noqa: E402
from test_lockstep import Pair  # noqa: E402
from chip2 import SECOND, Chip2  # noqa: E402


def word(r):
    """Any instruction, but `halt` and endless waiting only now and then"""
    while True:
        w = r.getrandbits(16)
        op = w >> 12
        if op == 15 and w & 1 or op == 11:
            if r.random() < 0.9:
                continue
        if op in (4, 5) and r.random() < 0.7:
            w &= ~0x1C0                         # near address 0
        if op == 7 and r.random() < 0.3:
            w = w & ~0xFF | r.choice((0x80, 0xB4, 0xB0, 0xB8, 0x60, 0x6C))
        return w


def trial(seed, clocks=20_000, model=Chip2):
    """None, or where they part"""
    r, p = random.Random(seed), Pair(half=4)
    p.model = model(FIXES, SEARCH)
    p.chip.rst_n, p.n = 0, 0
    for _ in range(4):
        p.clock(0)
    for _ in range(4):
        p.clock()
    try:
        p.write(R.SRAM_BASE, [word(r) for _ in range(512)])
        for e in range(4):
            p.write(R.BANK_BASE + 32 * e, [r.getrandbits(16) for _ in range(32)])
        p.write(0x8000 | SECOND, [0x8000 | r.randrange(512)])
        p.write(R.glob(R.G_CTRL), [0x100])
        both, n, second = 0, 0, getattr(p.model.glue, "second", None)
        end = p.n + clocks
        while p.n < end:
            p.ui, p.low = r.getrandbits(5), r.getrandbits(8)
            p.clock(n=r.randrange(1, 200))
            n += 1
            both += p.model.glue.byte_run & (second.run if second else 0)
            what = r.randrange(6)
            if second and not second.run and r.random() < 0.7:
                what = 2
            elif not p.model.glue.byte_run and r.random() < 0.7:
                what = 3
            if what == 0:
                p.read(r.choice((r.randrange(512), 0x8000 | SECOND, R.glob(R.BE_STAT), R.glob(R.MBOX))), r.randrange(1, 3))
            elif what == 1:
                p.write(r.randrange(512), [word(r)])
            elif what == 2:
                p.write(0x8000 | SECOND, [r.choice((0x8000, 0x8000, 0x8000, 0)) | r.randrange(512)])
            elif what == 3:
                p.write(R.glob(R.G_CTRL), [r.choice((0x100, 0x500, 0x500, 0x500, 0x200))])
        ram = p.read(0, 512)
        if ram != p.model.ram:
            return "memory", both, n
    except AssertionError as x:
        return str(x)[:200], both, n
    return None, both, n


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        print(i, *trial(f"{seed}/{i}"), flush=True)
