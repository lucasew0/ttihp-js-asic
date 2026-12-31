"""python yielding/tumble.py SEED 0 20 (prints what is wrong, how many races were lost, and in how many of them the engine let go in the same clock): four bit-engines with random programs full of `out ... look yield`,
other instructions between them, random codes, lanes and speeds, on pins that somebody else pulls low at random; a host that writes queues, flags, starts and stops. Verilog and golden
model (yielding.py) side by side, pins on every clock."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)

from design import FIXES, SEARCH  # noqa: E402
from lib.board import R  # noqa: E402  (first: it sets the paths)
from braavos.byteasm import assemble  # noqa: E402
from test_lockstep import Pair  # noqa: E402
from yielding import Yielding, YieldingChip  # noqa: E402


def word(r):
    x = r.random()
    if x < 0.75:
        return 0x4000 | r.choice((0, 0, 0, 0x100, 0x200)) | r.randrange(4) << 6 | r.choice((r.getrandbits(4), 6))     # out lN tsr [crc] [look] [yield]
    if x < 0.9:
        return 0xC000 | r.choice((2, 2, r.getrandbits(8)))                                                                        # ctl (it may forget the loss, stop or ask for an interrupt)
    w = r.getrandbits(16)
    return w if w >> 13 != 1 or r.random() < 0.1 else w & 0x1FFF                                                # few that wait


def trial(seed, clocks=15_000, model=YieldingChip):
    r, p = random.Random(seed), Pair(half=4)
    p.model, count = model(FIXES, SEARCH), [0, 0]
    old = Yielding.raw_level

    def counted(self, instr, lane, b, wire):
        lost = self.s.collision
        level = old(self, instr, lane, b, wire)
        count[0] += self.raised and not lost
        count[1] += level != b and not lost
        return level
    Yielding.raw_level = counted
    try:
        p.chip.rst_n, p.n = 0, 0
        for _ in range(4):
            p.clock(0)
        for _ in range(4):
            p.clock()
        for e in range(4):
            p.write(R.BANK_BASE + 32 * e, [word(r) for _ in range(32)])
            for reg, v in ((R.E_DIV_INT, r.choice((1, 1, 2, 3))), (R.E_SHIFT, r.getrandbits(11) | 0x400), (R.E_CODE, r.choice((0, 0, 0, 0x100, r.getrandbits(11)))),
                           (R.E_LANECFG, r.getrandbits(16)), (R.E_SSCFG, r.getrandbits(3))):
                p.write(R.eng(e, reg), [v])
        for k in range(8):
            p.write(R.glob(R.G_PINSEL) + k, [r.getrandbits(16)])
        p.write(0, assemble(f"li r1, {r.getrandbits(16)}\nli r2, {r.getrandbits(16) | 1}\nl: " + "\n".join(f"add r1, r2\nout r1, {k}" for k in (0x0C, 0x2C, 0x4C, 0x6C)) + "\nb l")[0])
        p.write(R.glob(R.G_CTRL), [0x50F])                              # the byte-engine keeps the queues full
        end = p.n + clocks
        while p.n < end:
            p.ui, p.low = r.getrandbits(5), r.getrandbits(8) & r.getrandbits(8)
            p.clock(n=r.randrange(1, 40))
            e, what = r.randrange(4), r.randrange(9)
            if what < 4:
                for _ in range(3):
                    p.write(R.eng(e, R.E_TXFIFO), [r.getrandbits(16)])
            elif what == 4:
                p.write(R.eng(e, R.E_FLAGS), [r.getrandbits(4)])
            elif what == 5:
                p.read(R.eng(e, r.choice((R.E_STATUS, R.E_RXFIFO))), 1)
            elif what > 5:
                p.write(R.glob(R.G_CTRL), [r.choice((0x100, 0x10F, 0x100 | 1 << e))])
    except AssertionError as x:
        return str(x)[:200], *count
    finally:
        Yielding.raw_level = old
    return None, *count


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        print(i, *trial(f"{seed}/{i}"), flush=True)
