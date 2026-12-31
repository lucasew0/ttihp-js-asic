"""python landing/tumble.py SEED 0 20 (prints what is wrong, and how many different ways of waking up it saw): 512 random words of memory full of WAITEVs with every mask, register and jump, random
programs in the bit-engines, and a host that writes to the mailbox, the queues and the memory at random. Verilog and golden model (landing.py) side by side, pins on every clock and
the memory at the end."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from design import FIXES, SEARCH  # noqa: E402
from landing import LandingChip  # noqa: E402
from lib.board import R  # noqa: E402
from test_lockstep import Pair  # noqa: E402


def word(r):
    w = r.getrandbits(16)
    if r.random() < 0.3:
        return 0xB000 | r.getrandbits(4) << 8 | (r.getrandbits(8) | r.choice((0x10, 0x20, 0x01, 0x04)))
    if w >> 12 == 15 or w >> 12 == 7 and w & 0xFF in (0x80, 0xB2):      # no halt, and no stopping itself
        w &= 0x2FFF
    if w >> 12 in (4, 5) and r.random() < 0.7:
        w &= ~0x1C0                                                     # near address 0
    if w >> 12 == 7 and r.random() < 0.4:
        w = w & ~0xFF | r.choice((0xB0, 0xB8, 0x0C, 0x2C, 0x4C, 0x6C))
    return w


def trial(seed, clocks=20_000, model=LandingChip):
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
        p.write(R.glob(R.G_CTRL), [0x10F])
        end = p.n + clocks
        while p.n < end:
            p.ui, p.low = r.getrandbits(5), r.getrandbits(8)
            p.clock(n=r.randrange(1, 60))
            what = r.randrange(6)
            if what == 0:
                p.read(r.choice((r.randrange(512), R.glob(R.BE_STAT), R.glob(R.MBOX))), r.randrange(1, 3))
            elif what == 1:
                p.write(r.randrange(512), [word(r)])
            elif what < 4:
                p.write(r.choice((R.glob(R.MBOX), R.eng(r.randrange(4), R.E_TXFIFO))), [r.getrandbits(16)])
            elif what == 4:
                p.write(R.glob(R.G_CTRL), [r.choice((0x100, 0x50F, 0x10F))])
        p.write(R.glob(R.G_CTRL), [0x200])
        p.clock(n=60)
        ram = p.read(0, 512)
        if ram != p.model.ram:
            return "memory", len(p.model.landed)
    except AssertionError as x:
        return str(x)[:200], len(p.model.landed)
    return None, len(p.model.landed)


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        print(i, *trial(f"{seed}/{i}"), flush=True)
