"""python ontime/tumble.py SEED 0 20 (prints what is wrong, and how many appointments were kept, how many were late, how many edges got a time): four bit-engines with random programs full of
the two new waits, random lanes and speeds, on pins that change at random; a byte-engine that makes appointments a little ahead of the timer and takes the times away; a host that
writes queues, flags, the timer itself, starts and stops. Verilog and golden model (ontime.py) side by side, pins on every clock."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)

from design import FIXES, SEARCH  # noqa: E402
from lib.board import R  # noqa: E402  (first: it sets the paths)
from braavos.byteasm import assemble  # noqa: E402
from ontime import OnTimeChip  # noqa: E402
from test_lockstep import Pair  # noqa: E402

TIMER = R.glob(R.TIMER)
BUSY = """
        li   r5, 0x80B8
l:      ld   r1, [r5]
        ldi  r2, {a}
        add  r1, r2
        out  r1, 0x0C
        out  r1, 0x2C
        addi r1, r1, {b}
        out  r1, 0x4C
        in   r3, 0x0D
        in   r3, 0x2D
        out  r1, 0x6C
        in   r3, 0x4D
        in   r3, 0x6D
        b    l
"""


def word(r):
    x = r.random()
    if x < 0.8:
        return 0x2000 | r.randrange(4) << 11 | r.choice((0, 0, 0, 0x100, 0x200)) | r.choice((5, 5, 5, 6)) | r.getrandbits(4) << 4
    if x < 0.9:
        return 0x4000 | r.getrandbits(8)
    w = r.getrandbits(16)
    return w if w >> 13 != 1 or r.random() < 0.1 else w & 0x1FFF                # few that wait for something else


def trial(seed, clocks=12_000, model=OnTimeChip):
    r, p = random.Random(seed), Pair(half=4)
    p.model, count = model(FIXES, SEARCH), [0, 0, 0]
    kind = p.model.kind

    class Counted(kind):
        def op_wait(self, instr, lin, fifo, act):
            late = (self.now - fifo.tx_head) & 0xFFFF != 0
            super().op_wait(instr, lin, fifo, act)
            if instr & 15 == 5 and act.tx_pop:
                count[late] += 1
            count[2] += act.rx_push
    p.model.kind = Counted
    try:
        p.chip.rst_n, p.n = 0, 0
        for _ in range(4):
            p.clock(0)
        for _ in range(4):
            p.clock()
        for e in range(4):
            p.write(R.BANK_BASE + 32 * e, [word(r) for _ in range(32)])
            for reg, v in ((R.E_DIV_INT, r.choice((1, 1, 2, 3))), (R.E_SHIFT, r.getrandbits(12)), (R.E_LANECFG, r.getrandbits(16)), (R.E_SSCFG, r.getrandbits(4)),
                           (R.E_LANEIN0, r.randrange(8) | r.randrange(8) << 5), (R.E_LANEIN1, r.randrange(16, 21) | r.randrange(8) << 5)):
                p.write(R.eng(e, reg), [v])
            p.write(R.eng(e, R.E_WRAP), [31])
        for k in range(8):
            p.write(R.glob(R.G_PINSEL) + k, [r.getrandbits(16)])
        p.write(0, assemble(BUSY.format(a=r.choice((30, 60, 120)), b=r.choice((3, 30))))[0])
        p.write(R.glob(R.G_CTRL), [0x50F])
        end = p.n + clocks
        while p.n < end:
            p.ui, p.low = r.getrandbits(5), r.getrandbits(8) & r.getrandbits(8)
            p.clock(n=r.randrange(1, 40))
            e, what = r.randrange(4), r.randrange(20)
            if what < 4:
                p.write(R.eng(e, R.E_TXFIFO), [p.model.glue.timer + r.choice((0, 60, 100, 100, 200, 300) if r.random() < 0.95 else (32767, 32768, r.getrandbits(16))) & 0xFFFF])
            elif what == 4:
                p.write(R.eng(e, R.E_FLAGS), [r.getrandbits(4)])
            elif what < 8:
                p.read(R.eng(e, r.choice((R.E_STATUS, R.E_RXFIFO))), 1)
            elif what == 8 and r.random() < 0.1:
                p.write(TIMER, [r.getrandbits(16)])
            elif what < 14:
                p.write(R.glob(R.G_CTRL), [r.choice((0x10F, 0x10F, 0x100 | 1 << e, 0x100 | 0x11 << e))])
    except AssertionError as x:
        return str(x)[:200], *count
    return None, *count


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        print(i, *trial(f"{seed}/{i}"), flush=True)
