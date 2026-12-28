"""The feeder at work: made-up jobs, rings, stops, and the byte-engine's timing beside it."""

import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]
from jobs import FEED, UIO, Bench, R, basm, draw, play  # noqa: E402

RUN, ENDLESS, RX = 0x80, 8, 4


@pytest.mark.parametrize("seed", range(6))
def test_job(seed):
    assert play(draw(random.Random(f"test feeder {seed}")), 3, "feeder")


def sender(b, tick=8):
    b.engine(0, " wait txavail\n set l0=0\n.wrap_target\n out l0 tsr\n.wrap", tick * 1000 / 60, out={0: UIO}, bits=8, lsb=True)
    b.engine(1, " wait fall l0 resync\n.wrap_target\n in l0\n.wrap", tick * 1000 / 60, read={0: UIO}, rx_bits=8, lsb=True, autopush=True)


def test_ring_and_stop():
    """Eight words of memory go out for ever, are stopped, and go on where they stopped; the count and DONE are right."""
    b = Bench(1)
    sender(b)
    ring = [0x80 + 7 * k for k in range(8)]
    b.write(0x40, ring)
    b.write(R.glob(FEED + 1), [0x43, 5])                    # starts inside the ring
    b.write(R.glob(FEED), RUN | ENDLESS | 2 << 4 | 0)       # 8 words
    b.write(R.glob(FEED + 5), [0x80, 40])
    b.write(R.glob(FEED + 4), RUN | RX | 1)
    b.write(R.glob(R.G_CTRL), 3)
    b.clock(8 * 8 * 20)
    b.write(R.glob(FEED), 0)
    b.clock(8 * 8 * 8)                                      # the queue runs dry, the line waits
    assert b.read(R.glob(FEED)) == ENDLESS | 2 << 4 and b.read(R.glob(FEED + 2)) == 5
    at = b.read(R.glob(FEED + 1))
    assert 0x40 <= at < 0x48
    b.write(R.glob(FEED), RUN | ENDLESS | 2 << 4 | 0)
    b.clock(8 * 8 * 40)
    assert b.read(R.glob(FEED + 4)) == 0x200 | RX | 1 and b.read(R.glob(FEED + 2 + 4)) == 0
    got = b.read(0x80, 40)
    assert got[:16] == [ring[(3 + k) % 8] for k in range(16)]
    b.write(R.glob(FEED + 4), 0)
    assert b.read(R.glob(FEED + 4)) & 0x380 == 0            # DONE is gone


def test_byte_engine_keeps_its_pace():
    """The same program takes the same clocks with four channels busy and with none, and a finished channel wakes it."""
    took = []
    for busy in (0, 1):
        b = Bench(1)
        sender(b, 2)
        b.write(0x100, [random.Random(1).getrandbits(8) for _ in range(256)])
        code, _ = basm(" ldi r1, 0\n out r1, 0xB8\n ldi r2, 200\nl: ld r3, [r2+5]\n st r3, [r0+28]\n addi r2, r2, -1\n bne l\n in r4, 0xB8\n"
                       " st r4, [r0+29]\n waitev 0x40\n in r4, 0xC2\n st r4, [r0+30]\n halt")
        b.write(0, code)
        b.write(30, [77])
        if busy:
            b.write(R.glob(FEED + 5), 0x100)
            b.write(R.glob(FEED + 4), RUN | ENDLESS | 5 << 4 | RX | 1)
            b.write(R.glob(FEED + 1), [0x100, 400 & 511])
        b.write(R.glob(R.G_CTRL), 0x503)
        b.write(R.glob(FEED), RUN * busy | 6 << 4)               # in both, since the host's own access costs the program a clock
        b.clock(12000)
        took.append(b.read(29))
        assert b.read(30) == (0 if busy else 77)
    assert took[0] == took[1] > 4000
