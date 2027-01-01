"""Can a real computer talk to the chip, and how fast? (The sentences about it in the chip's manual are tested in ../manual.)"""

import random

import pytest

import forgets
import window
from lib.prove import Counterexample
from talk import PADS, SLOW, T, Computer, Wire, ragged, read, table, write

LIMITS = {"low": 5, "high": 5, "setup": 1, "hold": 5, "lead": 1, "trail": 5, "rest": 5, "quiet": 5, "leave": 1}       # quarters of a clock


def test_every_order_of_events():
    assert window.walk(LIMITS, 4, 1) is None and window.walk.states > 50_000


@pytest.mark.parametrize("rule", window.RULES)
def test_nothing_may_be_shorter(rule):
    assert window.walk({**LIMITS, rule: LIMITS[rule] - 1}, 4, 1)


def test_the_verilog_on_the_limits():
    assert [ragged({k: v / 4 for k, v in LIMITS.items()}, s) for s in range(10, 20)] == [0] * 10


def test_a_rise_for_another_chip_just_before_cs_rises_does_no_harm():
    """window.py forbids it, because the chip may see a bit too many. But that bit is forgotten with the message"""
    assert not any(ragged({**{k: v / 4 for k, v in LIMITS.items()}, "leave": -.5}, s) for s in range(10))
    assert any(ragged({**{k: v / 4 for k, v in LIMITS.items()}, "quiet": .5}, s) for s in range(4))           # just before CS_n falls it does


def test_reading_and_the_board():
    """(writing, reading) right, of 12 phases"""
    for d in (3, 4, 5, 6, 8, 10):
        assert table(d * T, d * T / 2, rounds=1)[0] == 12                       # writing is right even at clk/3
    assert table(8 * T, 4 * T, delay=0) == (12, 12)                             # what all our benches do
    w, r = table(8 * T, 4 * T, delay=PADS)
    assert w == 12 and 0 < r < 12                                               # and what a board makes of it
    assert table(8 * T, 8 * T) == table(6 * T, 6 * T) == table(10 * T, 5 * T) == (12, 12)


def test_nothing_is_left_of_a_message():
    port = dict(commands=(0x03, 0x0B, 0x13, 0x1B), silent=False, writes=(0x02, 0x0A, 0x12, 0x1A))      # all that this host port knows; MISO greets
    assert forgets.prove(**port) == 23
    with pytest.raises(Counterexample):
        forgets.prove(quiet_clock=False, **port)
    for needed in ("command", "address", "high byte", "word that was fetched", "word that is sent"):          # each part of the induction is used
        with pytest.raises(Counterexample):
            forgets.prove(without=needed, **port)


def test_a_computer_that_starts_again():
    """Its pins fall to 0 at any moment, CS_n too, stay there while it starts, and rise again: the pins of an RP2350 have a pull-down"""
    judge = Computer(**SLOW)
    for cut in range(0, 57, 3):
        for order in range(6):
            w, rng = Wire(phase=cut + order, seed=cut), random.Random(cut)
            w.talk(judge, write(7, [0xAAAA, 0xBBBB]))
            edges, _, _ = judge.message(write(7, [0x1234, 0x5678]), w.now, cut)
            stop = edges[-2][0]                                                 # before it lifts CS_n
            pins = [(5, 0), (6, 0), (7, 0)]
            rng.shuffle(pins)
            w.run([e for e in edges if e[0] <= stop] + [(stop + 40 + 30 * i * rng.random(), p, v) for i, (p, v) in enumerate(pins)], stop + 5000)
            w.run([(stop + 5000, 6, 1)], stop + 6000)
            w.now = stop + 6000
            n = max(0, cut - 24) // 16
            assert read(w, judge, 7, 2) == [0x1234, 0x5678][:n] + [0xAAAA, 0xBBBB][n:], (cut, order)


def test_the_raspberry_pi():
    pytest.importorskip("pioemu")
    from hosts import AT_THE_END, AT_THE_RISE, Pio, pl022
    from talk import exchange

    def share(computer):
        done = [exchange(Wire(phase=i * T / 12, seed=i), computer, random.Random(i), rounds=1) for i in range(12)]
        return sum(not a for a, _ in done), sum(not b for _, b in done)
    tick = T / 2                                                                # 120 MHz, twice our clock
    assert share(pl022(12 * T, 0)) == (0, 0) and share(pl022(12 * T, 3)) == (12, 12)
    assert share(Pio(AT_THE_RISE, 16, tick)) == (12, 0)                         # the usual program at clk/8: it writes, and never reads right
    assert share(Pio(AT_THE_RISE, 24, tick)) == (12, 12)
    assert share(Pio(AT_THE_END, 16, tick)) == share(Pio(AT_THE_END, 12, tick)) == (12, 12)
