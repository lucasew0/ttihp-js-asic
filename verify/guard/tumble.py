"""python guard/tumble.py SEED 0 20 (prints what is wrong, how often the watchdog started the byte-engine again, how many writes the fence refused): 7 random pointers and 82 random words of memory that
write everywhere and lose their way, random programs in the bit-engines, and a host that moves the fence, the timer and the watchdog. Verilog and golden model (guard.py) side by side,
pins on every clock and a good part of the memory at the end."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from design import FIXES, SEARCH  # noqa: E402
from guard import FENCE, HIGH, GuardChip  # noqa: E402
from lib.board import R  # noqa: E402
from test_lockstep import Pair  # noqa: E402

TIMER, GUARD, UPPER = R.glob(R.TIMER), R.glob(FENCE), R.glob(HIGH)


def word(r):
    w = r.getrandbits(16)
    if r.random() < 0.15:
        return 0x5000 | r.getrandbits(12)                               # writes, near to where the registers point
    if r.random() < 0.05:
        return 0xB000 | r.getrandbits(8)
    if w >> 12 == 7 and r.random() < 0.4:
        w = w & ~0xFF | r.choice((0xB0, 0xB6, 0xB7, 0xB8, 0x80, 0x0C))
    if w >> 12 in (11, 15) and r.random() < 0.8:                        # sleeping and halting only now and then
        w &= 0x5FFF
    return w


def trial(seed, clocks=10_000, model=GuardChip):
    r, p = random.Random(seed), Pair(half=4)
    p.model = model(FIXES, SEARCH)
    p.chip.rst_n, p.n = 0, 0
    for _ in range(4):
        p.clock(0)
    for _ in range(4):
        p.clock()
    count = lambda: (getattr(p.model, "barks", 0), getattr(p.model, "refusals", 0))
    fence = lambda: (p.write(GUARD, [r.choice((r.getrandbits(9), r.getrandbits(6))) | r.choice((0, 0x400, 0x600, 0xE00, 0xC00))]), p.write(UPPER, [r.getrandbits(r.choice((5, 9, 9)))]))
    try:
        pointers = [w for i in range(1, 8) for w in (0x2000 | i << 9 | r.getrandbits(8), 0x3000 | i << 9 | r.randrange(2))]
        p.write(R.SRAM_BASE, pointers + [word(r) for _ in range(82)])
        for e in range(4):
            p.write(R.BANK_BASE + 32 * e, [r.getrandbits(16) for _ in range(32)])
        fence()
        p.write(R.glob(R.G_CTRL), [0x10F])
        end = p.n + clocks
        while p.n < end:
            p.ui, p.low = r.getrandbits(5), r.getrandbits(8)
            p.clock(n=r.randrange(1, 90))
            what = r.randrange(8)
            if what == 0:
                p.read(r.choice((r.randrange(500), R.glob(R.BE_STAT), GUARD, UPPER, R.glob(R.MBOX))), r.randrange(1, 3))
            elif what == 1:
                p.write(r.randrange(14, 512), [word(r)])
            elif what == 2:
                p.write(r.choice((R.glob(R.MBOX), R.eng(r.randrange(4), R.E_TXFIFO))), [r.getrandbits(16)])
            elif what < 5:
                p.write(TIMER, [0xFFFF - r.randrange(100)])             # so it turns over often
            elif what == 5 and r.random() < 0.3:
                fence()
            elif what == 6 and r.random() < 0.3:
                p.write(R.glob(R.G_CTRL), [r.choice((0x100, 0x50F, 0x10F, 0x200))])
        p.write(R.glob(R.G_CTRL), [0x200])
        p.clock(n=60)
        for at, n in ((0, 48), (r.randrange(48, 400), 48), (r.randrange(448, 480), 32)):
            if p.read(at, n) != p.model.ram[at:at + n]:
                return "memory", *count()
    except AssertionError as x:
        return str(x)[:200], *count()
    return None, *count()


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        print(i, *trial(f"{seed}/{i}"), flush=True)
