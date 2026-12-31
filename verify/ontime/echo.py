"""python ontime/echo.py SEED 0 20: whatever happens on one wire happens again on another wire a chosen number of clocks later, edge for edge.

`stamp`: engine 0 notes the moment of each edge, the byte-engine adds the delay, engines 1 and 2 play the edges at that moment on two pins. The byte-engine is also busy with something else in
between, so that it comes to the edges sooner or later. `today`: the best program that we know for the chip that we have. Engine 0 reports an edge, the byte-engine looks at the timer, works
out how long to wait and gives that to an engine as the length of one tick. It can hold one edge at a time. Prints how many clocks each edge is off, compared with the median."""

import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.board import Board, R  # noqa: E402  (first: it sets the paths)
from braavos.bitasm import assemble as bits  # noqa: E402
from braavos.byteasm import assemble  # noqa: E402
from design import CHIP, TOP  # noqa: E402

E = lambda e, r: R.eng(e, r) & 0xFF
LOOK = """
loop:   ldi  r6, {busy}
work:   addi r6, r6, -1                 ; something else that has to be done all the time
        bne  work
        in   r5, {status}
        andi r5, 0x20
        beq  loop
"""
STAMP = """
        li   r2, {delay}
""" + LOOK + """
        in   r1, {rx}
        add  r1, r2
        out  r1, {tx1}
        out  r1, {tx2}
        b    loop
"""
TODAY = """
        li   r2, {delay}
        ldi  r4, 1
""" + LOOK + """
        in   r3, 0xB8
        in   r1, {rx}
        in   r1, 0xB8
        sub  r3, r1
        add  r3, r2
        out  r3, {div}
        out  r4, {ctrl}
        out  r4, {div}                  ; (the tick after that one is short again)
        b    loop
"""


def play(kind, delay, gaps, busy=1):
    """The moments, in clocks, of the edges on the input and on uo0 and uo1"""
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    seen = {k: [] for k in ("in", "a", "b")}
    lanes = dict(lanein0=R.lane_in(R.ui(0), R.ui(0)), lanein1=R.lane_in(R.ui(0), R.ui(0)))
    if kind == "stamp":
        b.setup_engine(0, bits("wait rise l0 stamp\nwait fall l0 stamp"), 1, 0, 0, 0, **lanes)
        for e in (1, 2):
            b.setup_engine(e, bits("wait time side 0\nwait time side 1"), 1, 0, 0, R.lane_cfg({0: {"oe", "inv_out"}}), 0, 0, 0)
            b.write(R.glob(R.G_PINSEL) + R.uo(e - 1), R.pinsel(e, 0))
        start = 0x507
    else:
        b.setup_engine(0, bits("wait rise l0\npush\nwait fall l0\npush"), 1, 0, 0, 0, **lanes)
        b.setup_engine(1, bits("nop\nnop side ~\nhalt"), 1, 0, 0, R.lane_cfg({0: {"oe", "inv_out"}}), 0, 0, 0)
        b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(1, 0))
        start = 0x501
    b.write(0, assemble((STAMP if kind == "stamp" else TODAY).format(
        delay=delay, busy=busy, status=E(0, R.E_STATUS), rx=E(0, R.E_RXFIFO), tx1=E(1, R.E_TXFIFO), tx2=E(2, R.E_TXFIFO), div=E(1, R.E_DIV_INT), ctrl=E(1, R.E_CTRL)))[0])
    b.write(R.glob(R.G_CTRL), start)
    b.clock(100)
    before = [0, 0, 0]

    def look(s):
        for i, (k, v) in enumerate((("in", b.ui & 1), ("a", s.uo_out & 1), ("b", s.uo_out >> 1 & 1))):
            if v != before[i]:
                seen[k].append(b.n)
                before[i] = v
    b.every_clock.append(look)
    for i, g in enumerate(gaps):
        b.ui = b.ui & ~1 | (i + 1 & 1)
        b.clock(g)
    b.clock(delay + 500)
    return seen


def off(a, b):
    """How many clocks each echo is off, compared with the median"""
    if len(a) != len(b):
        return None
    d = [y - x for x, y in zip(a, b)]
    return sorted(set(x - int(statistics.median(d)) for x in d))


if __name__ == "__main__":
    for i in range(int(sys.argv[2]), int(sys.argv[3])):
        r = random.Random(f"{sys.argv[1]}/{i}")
        delay, busy = r.randrange(300, 1500), r.choice((1, 3, 6))
        gaps = [r.randrange(max(100, delay // 4 + 60), delay) for _ in range(40)]
        x, slow = play("stamp", delay, gaps, busy), [r.randrange(delay + 200, delay + 900) for _ in range(40)]
        y = play("today", delay, slow, busy)
        print(i, delay, busy, "stamp", off(x["in"], x["a"]), "both pins on one clock" if x["a"] == x["b"] else "NOT TOGETHER", "  today, only with one edge at a time:", off(y["in"], y["a"]), flush=True)
