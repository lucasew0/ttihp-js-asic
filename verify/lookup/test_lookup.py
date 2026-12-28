"""python -m pytest lookup. The computer needs lookup/fetch.sh and is left out without it."""

import os
import random

import pytest

import boot
import flash
from device import CHIP, ENDLESS, FEED, LOOK, RUN, TOP, Board, Device, R, assemble, device, read

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.mark.parametrize("late, period", [(0, 145), (1, 115)])
@pytest.mark.parametrize("d", [Device(), Device(1, 7, 8, 3), Device(4, 5, 16, 1), Device(2, 6, 16, 2)], ids=str)
def test_every_register(d, late, period):
    rng = random.Random(f"{d} {late}")
    registers = [rng.getrandbits(d.data) for _ in range(1 << d.address)]
    b = device(d, late, registers)
    order = list(range(1 << d.address))
    rng.shuffle(order)
    for a in order:
        assert read(b, d, a, period, rng, pause=300) == registers[a], a
    for a in order[:20]:
        assert read(b, d, a, 1000, rng) == registers[a], a


def test_beside_a_busy_byte_engine():
    d, rng = Device(), random.Random(3)
    registers = [rng.getrandbits(8) for _ in range(256)]
    b = device(d, 0, registers, busy=True)
    assert all(read(b, d, a, 165, rng, pause=300) == registers[a] for a in range(0, 256, 3))
    before = b.read(61)
    b.clock(1000)
    assert b.read(61) != before                             # it really works all the time


def test_control_without_the_channel():
    d, rng = Device(), random.Random(4)
    registers = [rng.getrandbits(8) for _ in range(256)]
    b = device(d, 0, registers)
    b.write(R.glob(FEED), 0)
    assert sum(read(b, d, a, 1000, rng) == registers[a] for a in range(0, 256, 5)) < 5


class Reader:
    """An SPI master at any clock and phase; stops after any number of bits."""

    def __init__(self, b, rng):
        self.b, self.rng = b, rng

    def go(self, bits, n, period, cs=2, miso=0):
        """Sends `bits`, then takes n bits."""
        b, out, t, ns = self.b, [], self.b.ns + self.rng.uniform(0, 17), 1000 / 60
        low = b.ui & ~(1 << cs) & ~3

        def until(when, level):
            while b.ns + ns < when:
                b.ui = level
                b.clock()

        until(t, b.ui)
        for bit in bits + [None] * n:
            v = self.rng.getrandbits(1) if bit is None else bit
            until(t + period / 2, low | v << 1)
            out.append(b.sim.uo_out >> miso & 1)
            until(t + period, low | v << 1 | 1)
            t += period
        until(t + period / 2, low)
        b.ui = low | 1 << cs
        b.clock(int(period / ns) + 1)
        return out[len(bits):]


def number(v, n):
    return [v >> k & 1 for k in range(n - 1, -1, -1)]


def test_flash():
    """Any byte address, any length, stopped in the middle of anything, other commands in between: the next answer is always right."""
    rng = random.Random(5)
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = 4
    words = [rng.getrandbits(16) for _ in range(512)]
    flash.setup(b, words)
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(20)
    memory = [x for w in words for x in number(w, 16)]
    r = Reader(b, rng)
    for k in range(250):
        a, n = rng.getrandbits(24), rng.choice((8, 16, 32, rng.randint(1, 200)))
        slow = a & 1                                        # an odd address has to throw 8 bits away first
        period = rng.uniform(275, 500) if slow else rng.choice((103, 110, rng.uniform(103, 400)))
        got = r.go(number(3, 8) + number(a, 24), n, period)
        at = (a & 1023) * 8
        assert got == [memory[(at + i) % 8192] for i in range(n)], (k, hex(a), n, period)
        if rng.random() < .2:
            r.go(number(rng.choice((0xFF, 0xAB, 0x9F, 0x02, 0x0B)), 8), rng.choice((0, 24, 40)), 110)


def test_two_devices_at_once():
    """Two chip selects, two tables, two channels, in any order on the same clock and data lines."""
    rng = random.Random(6)
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = 4 | 8
    tables = [[rng.getrandbits(16) for _ in range(128)] for _ in range(2)]
    flash.setup(b, tables[0], base=0)
    flash.setup(b, tables[1], base=128, engine=1, pins=(0, 1, 3), miso=1, channel=2)
    b.write(R.glob(R.G_CTRL), 3)
    b.clock(20)
    r = Reader(b, rng)
    for k in range(100):
        e, a, n = rng.getrandbits(1), rng.randrange(0, 256, 2), rng.randint(8, 60)
        want = [x for w in tables[e][a // 2:] + tables[e] for x in number(w, 16)][:n]
        assert r.go(number(3, 8) + number(a, 24), n, 110, cs=2 + e, miso=e) == want, (k, e, a, n)


def test_counted_answers():
    """LEFT words to an answer and not one more, round the ring; the end of an answer wakes nobody."""
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.write(R.SRAM_BASE + 16, list(range(100, 108)))
    b.setup_engine(0, assemble("push\nhalt"), div=1)
    status = R.eng(1, R.E_STATUS)
    for words in (1, 2, 3, 4):
        b.write(R.glob(FEED + 1), [16, words])
        b.write(R.glob(FEED), LOOK | RUN | 2 << 4 | 0 | 1 << 11)
        b.setup_engine(1, assemble(".wrap_target\npull block\nout l0 tsr\n.wrap"), div=1)
        for _ in range(2):
            b.write(R.eng(0, R.E_CTRL), 3)                  # asks for word 0
            b.clock(60)
            assert b.read(status) >> 8 & 7 == words, words  # all wait in the queue; the ones of the answer before are gone
            assert b.read(R.glob(FEED + 4)) & 0x380 == 0 and b.read(R.glob(FEED + 2)) == words


def test_code_on_the_way_through():
    """4B5B: what one engine receives in groups of 4 bits leaves another as the groups of 5 that a table says, in time and without software."""
    code = [0x1E, 0x09, 0x14, 0x15, 0x0A, 0x0B, 0x0E, 0x0F, 0x12, 0x13, 0x16, 0x17, 0x1A, 0x1B, 0x1C, 0x1D]
    b, rng, bit = Board(CHIP, TOP, uio_in=0xFF, ena=1), random.Random(7), 20
    b.write(R.SRAM_BASE + 32, code)
    b.setup_engine(0, assemble("wait fall l0 resync\nnop\n.wrap_target\nin l0 [1]\n.wrap"), div=bit // 2,
                   shift=R.shift_cfg(rx_bits=4, rx_lsb=False, autopush=True), lanein0=R.lane_in(R.uio(0), 31))
    b.setup_engine(1, assemble(".wrap_target\nout l0 tsr\n.wrap"), div=bit * 4 // 5, shift=R.shift_cfg(tx_bits=5, tx_lsb=False), lanecfg=R.lane_cfg({0: {"oe"}}))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(1, 0))
    b.write(R.glob(FEED + 1), [32, 1])
    b.write(R.glob(FEED), LOOK | RUN | 3 << 4 | 0 | 1 << 11)
    b.write(R.glob(R.G_CTRL), 3)
    b.clock(20)
    data = [rng.getrandbits(4) for _ in range(300)]
    out = []
    b.every_clock.append(lambda s: out.append(s.uo_out & 1))
    for v in [0] + [x for d in data for x in number(d, 4)]:
        b.sim.uio_in = 0xFE | v
        b.clock(bit)
    want = [x for d in data for x in number(code[d], 5)]
    first = out.index(0)                                    # every code word the table begins with has a 0 in a known place
    lead = want.index(0) * 16
    got = [out[first - lead + 8 + 16 * i] for i in range(len(want) - 10)]
    assert got == want[:-10]


@pytest.mark.skipif(not os.path.isdir(os.path.join(HERE, "ip")), reason="run lookup/fetch.sh first")
def test_a_processor_boots_from_it():
    code = boot.compiled()
    text, _ = boot.boot(code, 9)
    assert text == boot.expected(code)
