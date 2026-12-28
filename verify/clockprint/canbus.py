"""A CAN bus at 500 kbit/s whose nodes have clocks of their own, drawn as edges for the simulated chip."""

import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../../sw", "../../test")]

from design import CHIP, TOP  # noqa: E402
from lib.board import CLOCK_NS, Board  # noqa: E402
from protocols import can  # noqa: E402

BIT_NS = 2000.0


class Node:
    """`ppm`: how much faster than nominal its clock runs; it wanders by `wander` a second (one standard deviation)."""

    def __init__(self, ppm, wander=0.0):
        self.ppm, self.wander = ppm, wander

    def bit(self, rng, seconds):
        self.ppm += rng.gauss(0, self.wander) * math.sqrt(seconds) if self.wander else 0
        return BIT_NS / (1 + self.ppm * 1e-6)


class Bus:
    """The chip listens; `send` puts a frame on the wire. Edges move by `jitter` ns (one standard deviation)."""

    def __init__(self, rng, chip_ppm=0.0, jitter=5.0, chip_wander=0.0, files=CHIP):
        self.rng, self.jitter, self.clock = rng, jitter, Node(chip_ppm, chip_wander)
        self.board = Board(files, TOP, ena=1, uio_in=255) if files else None
        if files:
            self.board.host.set_input(0, 1)
            self.board.clock(20)
        self.t = 0.0                                    # ns since `begin`
        self.clocks = 0
        self.tick = CLOCK_NS / (1 + chip_ppm * 1e-6)

    def to(self, t, level):
        """The wire changes to `level` at t: the chip runs up to there and sees it on the next clock."""
        n = math.ceil((t - self.t0) / self.tick) - self.clocks
        if n > 0:
            self.board.sim.clocks(n)
            self.board.n += n
            self.clocks += n
        self.board.host.set_input(0, level)
        self.board.sim.ui_in = self.board.spi | self.board.ui

    def send(self, frame, node, idle_bits=None, seconds=0.0, rival=None, ack=True):
        """`seconds`: time that has passed for the drift, which need not be simulated. `rival`: a node that starts together
        with it and loses the arbitration, up to 150 ns earlier."""
        rng = self.rng
        self.tick = CLOCK_NS / (1 + self.clock.ppm * 1e-6)
        self.clock.bit(rng, seconds)
        bit = node.bit(rng, seconds)
        self.t0, self.clocks = 0.0, 0
        start = (rng.uniform(3, 9) if idle_bits is None else idle_bits) * BIT_NS + rng.random() * self.tick
        bits = frame.wire()
        last, out = 1, []
        for k, b in enumerate(bits):
            if b != last:
                t = start + k * bit + rng.gauss(0, self.jitter)
                if rival is not None and k == 0:
                    t -= rng.uniform(0, 150)
                out.append((t, b))
                last = b
        if ack:                                         # another node, on its own clock, after two delays
            k = len(bits) - can.EOF_BITS - 2
            at = start + k * bit + rng.uniform(80, 250)
            out += [(at, 0), (at + BIT_NS, 1)]
        for t, b in out:
            self.to(t, b)
        self.to(start + len(bits) * bit, 1)


def crystal(rng, sigma=20.0, limit=60.0):
    while abs(p := rng.gauss(0, sigma)) > limit:
        pass
    return p


def message(rng, ident):
    """A kind of frame: its identifier and length stay, its data changes like a counter and some readings."""
    size = rng.choice([4, 6, 8, 8, 8])
    return lambda: can.Frame(ident, rng.randbytes(size))


def seeded(seed):
    return random.Random(f"clockprint {seed}")
