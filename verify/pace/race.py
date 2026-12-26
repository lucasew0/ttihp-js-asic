"""How fast an SPI controller can clock the chip as a target: with WAIT instructions, and in step with SCK (pace).

    python pace/race.py

SPI mode 0, both directions at once. SCK has nothing to do with the chip's clock: its edges fall at any time, at
random offsets. The controller reads MISO at its rising edge, `BOARD` ns after the chip put it on the pin."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "../fuzz"))
from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

CLK = 1e3 / 60                  # ns
BOARD = 5.0                     # ns from pin to pin and back, taken off the time to read MISO
SCK, MOSI, CS = 1, 2, 4

WAITING = """
        wait low l2
        out l3 tsr
.wrap_target
        wait rise l0
        in l1
        wait fall l0
        out l3 tsr
.wrap
"""
RECEIVE = """
.wrap_target
        wait rise l0
        in l1
.wrap
"""
SEND = """
        wait low l2
        out l3 tsr
.wrap_target
        wait fall l0
        out l3 tsr
.wrap
"""
PACED = """
        wait txavail            ; an OUT that finds no word uses up its tick
        wait low l2 resync      ; one tick without an edge, for the first bit
        out l3 tsr
.wrap_target
        in l1                   ; at each rise
        out l3 tsr              ; at each fall
.wrap
"""
WAYS = {"WAIT, one engine": [(WAITING, 0)], "WAIT, two engines": [(RECEIVE, 0), (SEND, 0)],
        "paced, one engine": [(PACED, R.SS_PACE_BOTH)]}


def exchange(programs, mhz, words, rng, jitter=0):
    """(what the chip received, what the controller received) for `words` = [(there, back)] in one frame.
    Every edge of SCK and MOSI is up to `jitter` ns early or late."""
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = CS
    b.clock(4)
    for e, (text, pace) in enumerate(programs):
        b.setup_engine(e, assemble(text), div=1, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False), sscfg=pace,
                       lanecfg=R.lane_cfg({3: {"oe"}}), lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2)))
    sender = len(programs) - 1
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(sender, 3))
    b.write(R.glob(R.G_CTRL), (1 << len(programs)) - 1)
    for _, back in words:
        b.write(R.eng(sender, R.E_TXFIFO), back)
    half, t = 500 / mhz, rng.random() * CLK
    events, reads = [(t, None, CS, 0)], []
    t += 10 * CLK
    for there, _ in words:
        for i in range(7, -1, -1):
            events.append((t, None, MOSI, there >> i & 1))      # with the fall before, half a period early
            t += half
            events.append((t, "read", SCK, 1))
            t += half
            events.append((t, None, SCK, 0))
    events = sorted(((t + rng.uniform(-jitter, jitter), *e) for t, *e in events), key=lambda e: e[0])
    s, history = b.sim, []
    n = int(t / CLK) + 12
    ui, at = b.ui, 0
    for k in range(n):                                          # clock edge k is at k * CLK
        while at < len(events) and events[at][0] <= k * CLK:
            _, _, pin, level = events[at]
            ui = ui & ~pin | pin * level
            at += 1
        s.ui_in = 1 << 6 | ui
        s.clock()
        history.append(s.uo_out & 1)                            # on the pin from edge k on
    for when, what, _, _ in events:
        if what:
            reads.append(history[int((when - BOARD) / CLK)])
    b.ui = 0
    sent = [sum(v << 7 - i for i, v in enumerate(reads[8 * w:8 * w + 8])) for w in range(len(words))]
    got = [b.read(R.eng(0, R.E_RXFIFO)) for _ in words]
    return got, sent


def score(programs, mhz, frames=60, seed=1, jitter=0):
    """Frames of four bytes that arrive whole: (at the chip, at the controller)."""
    rng, there, back = random.Random(f"{seed} {mhz}"), 0, 0
    for _ in range(frames):
        words = [(rng.getrandbits(8), rng.getrandbits(8)) for _ in range(4)]
        got, sent = exchange(programs, mhz, words, rng, jitter)
        there += got == [a for a, _ in words]
        back += sent == [c for _, c in words]
    return there, back


if __name__ == "__main__":
    speeds = [4, 5, 6, 6.5, 7, 7.5, 8, 9, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 29]
    print("MHz".ljust(20), *(str(m).rjust(6) for m in speeds))
    for name, programs in WAYS.items():
        r = [score(programs, m) for m in speeds]
        print(name.ljust(20), *(f"{a:3}/{c:<2}" for a, c in r))
