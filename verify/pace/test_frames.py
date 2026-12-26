"""Pace, the awkward cases: a clock that starts right after the select, long frames, clocks while not
selected, frames cut short. The questions came from a review by another AI (Codex)."""

import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]
from race import BOARD, CLK, CHIP, CS, MOSI, PACED, SCK, TOP, Board, R, assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

BUF = 60
RECEIVE = """
        wait low l2
.wrap_target
        in l1
.wrap
"""
SELECT_GONE = """
.wrap_target
        wait rise l2
        irq
.wrap
"""
# Stores every word that arrives
STORE = """
        li r4, BUF
loop:   waitev 0x01
        in r1, 0x0D
        st r1, [r4]
        addi r4, r4, 1
        b loop
"""
# The same, and starts engine 0 again when engine 1 says that the select has gone
GUARD = """
        li r4, BUF
        ldi r2, 3
        ldi r3, 8
loop:   waitev 0x41
        in r1, 0x2B
        andi r1, 0x08
        bne over
        in r1, 0x0B
        andi r1, 0x20
        beq loop
        in r1, 0x0D
        st r1, [r4]
        addi r4, r4, 1
        b loop
over:   out r2, 0x00
        out r3, 0x2E
        b loop
"""


def chip(program, pace, bits=8, firmware=None, replies=()):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = CS
    b.clock(4)
    k = dict(div=1, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False, rx_bits=bits & 15), lanein0=R.lane_in(R.ui(0), R.ui(1)),
             lanein1=R.lane_in(R.ui(2)))
    b.setup_engine(0, assemble(program), sscfg=pace, lanecfg=R.lane_cfg({3: {"oe"}}), **k)
    b.setup_engine(1, assemble(SELECT_GONE), **k)
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 3))
    for v in replies:
        b.write(R.eng(0, R.E_TXFIFO), v)
    if firmware:
        b.write(R.SRAM_BASE, basm(firmware, consts={"BUF": BUF})[0])
    b.write(R.glob(R.G_CTRL), 0x103 if firmware else 3)
    b.clock(80)
    return b


def play(b, events, tail=3000):
    """Edges (ns, pin, level) into the chip. Returns uo[0] after each clock."""
    events, ui, at, out = sorted(events, key=lambda e: e[0]), b.ui, 0, []
    for k in range(int((events[-1][0] + tail) / CLK)):
        while at < len(events) and events[at][0] <= k * CLK:
            _, pin, level = events[at]
            ui, at = ui & ~pin | pin * level, at + 1
        b.sim.ui_in = 1 << 6 | ui
        b.sim.clock()
        out.append(b.sim.uo_out & 1)
    b.ui = ui
    return out


def clocks(t, half, bits):
    """Edges for `bits` from t on, the first rise half a period later; data moves just after each fall."""
    e = []
    for i, v in enumerate(bits):
        s = t + 2 * half * i
        e += [(s, MOSI, v), (s + half, SCK, 1), (s + 2 * half - 0.001, SCK, 0)]
    return e


def as_bits(words, n=8):
    return [w >> i & 1 for w in words for i in range(n - 1, -1, -1)]


def stored(b, n):
    return [b.read(R.SRAM_BASE + BUF + i) for i in range(n)]


@pytest.mark.parametrize("gap,received,replied", [(40, True, False), (80, True, True)])
def test_select_to_clock(gap, received, replied):
    """From the fall of the select to the first rise of SCK, 8 MHz: 40 ns to receive, 80 ns to reply as well."""
    rng, chip_ok, reply_ok = random.Random(gap), 0, 0
    for _ in range(40):
        there, back, t = rng.getrandbits(8), rng.getrandbits(8), 50 + rng.random() * CLK
        b = chip(PACED, R.SS_PACE_BOTH, replies=[back])
        out = play(b, [(t, CS, 0)] + clocks(t + gap - 62.5, 62.5, as_bits([there])))
        chip_ok += b.read(R.eng(0, R.E_RXFIFO)) == there
        reply_ok += [out[int((t + gap + 125 * i - BOARD) / CLK)] for i in range(8)] == as_bits([back])
    assert (chip_ok == 40, reply_ok == 40) == (received, replied)


@pytest.mark.parametrize("bits,mhz,ok", [(8, 15, True), (8, 18, False), (16, 29.5, True)])
def test_long_frame(bits, mhz, ok):
    """400 words in one frame, moved to SRAM as they come: 16-bit words keep up at any speed, 8-bit words to 16 MHz."""
    rng = random.Random(bits)
    words = [rng.getrandbits(bits) for _ in range(400)]
    b = chip(RECEIVE, R.SS_PACE_RISE, bits, STORE)
    t = 40 + rng.random() * CLK
    play(b, [(t, CS, 0)] + clocks(t + 200, 500 / mhz, as_bits(words, bits)))
    assert (stored(b, 400) == words) == ok
    assert b.read(R.eng(0, R.E_STATUS)) >> 2 & 1 == (not ok)            # a lost word raises ERROR


def test_nobody_empties_the_fifo():
    b = chip(RECEIVE, R.SS_PACE_RISE)
    play(b, [(50, CS, 0)] + clocks(250, 50, as_bits(range(1, 7))))
    assert [b.read(R.eng(0, R.E_RXFIFO)) for _ in range(4)] == [1, 2, 3, 4]
    assert b.read(R.eng(0, R.E_STATUS)) >> 2 & 1


@pytest.mark.parametrize("kind,firmware,high,ok", [
    ("whole", STORE, 100, True), ("noise", STORE, 2000, False), ("short", STORE, 2000, False),
    ("whole", GUARD, 1500, True), ("noise", GUARD, 1500, True), ("short", GUARD, 1500, True)])
def test_frames_in_a_row(kind, firmware, high, ok):
    """Twelve frames at 10 MHz, not selected for `high` ns between them. The bare program counts every clock, so
    clocks for another chip ("noise") or a frame cut inside a byte ("short") put it out of step for good.
    With engine 1 watching the select and the byte-engine starting engine 0 again, it recovers in 1.5 us."""
    for seed in range(5):
        rng = random.Random(seed)
        b, t, events, want = chip(RECEIVE, R.SS_PACE_RISE, 8, firmware), 40 + rng.random() * CLK, [], []
        for _ in range(12):
            bits = [rng.getrandbits(1) for _ in range(rng.randint(1, 32) if kind == "short" else 8 * rng.randint(1, 4))]
            events += [(t, CS, 0)] + clocks(t + 100, 50, bits)
            want += [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 7, 8)]
            t += 150 + 100 * len(bits)
            events.append((t, CS, 1))
            if kind == "noise":
                events += [e for e in clocks(t + 20, 50, [0] * rng.randint(1, 7))]
            t += high
        play(b, events)
        assert (stored(b, len(want)) == want) == ok, seed
