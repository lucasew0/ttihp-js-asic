"""Four motors at once, both ways on one wire each, judged by an ESC that takes only what the book says (motor.py)."""

import os
import random
import sys

import pytest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__))]

import esc
import motor
import quad
from quad import BROKEN, LOST

ROUND = {150: 18000, 300: 10000, 600: 7500, 1200: 6000}         # clocks from frame to frame: 3.3, 6, 8 and 10 kHz
BIT = {k: 60000 // k for k in ROUND}


def fly(kbit, seed, rounds=12, **k):
    """-> what was asked for and seen: a chip with four ESCs whose throttle changes now and then"""
    r, m = random.Random(f"{seed}/{kbit}"), k.pop("escs", None) or motor.motors(seed, kbit, both_ways=k.get("both_ways", True))
    k.setdefault("rounds", ROUND[kbit])
    q = quad.Quad(BIT[kbit], m, **k)
    for _ in range(3):
        q.asked = [(r.choice((0, 48, 2047, r.randrange(2048))), r.randrange(2)) for _ in range(4)]
        q.gas(q.asked)
        q.b.clock((rounds // 3 + 2) * k["rounds"])
    return q, m


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("kbit", list(ROUND))
def test_four_motors_hear_and_are_heard(kbit, seed):
    q, m = fly(kbit, seed)
    assert [x.wrong for x in m] == [[]] * 4 and q.fights == 0
    assert [x.frames[-1][1:] for x in m] == q.asked
    assert q.says() == [x.turn for x in m]
    starts = [[f[0] for f in x.frames] for x in m]
    assert starts[0] == starts[1] == starts[2] == starts[3], "not at the same moment"
    assert len(starts[0]) >= 12 and {b - a for a, b in zip(starts[0], starts[0][1:])} <= set(range(ROUND[kbit] - 25, ROUND[kbit] + 25))


@pytest.mark.parametrize("kbit", list(ROUND))
def test_one_way_dshot(kbit):
    q, m = fly(kbit, "one way", both_ways=False)
    assert [x.wrong for x in m] == [[]] * 4 and [x.frames[-1][1:] for x in m] == q.asked and len(m[0].frames) >= 12


@pytest.mark.parametrize("rate", [1.25, 1.3, 1.334])
@pytest.mark.parametrize("late", [25, 30, 38])
def test_answers_of_any_usual_speed_and_delay(rate, late):
    r = random.Random(f"{rate}{late}")
    for off in (-.015, .015):
        q, m = fly(600, "speed", 3, escs=[motor.Motor(600, rate, late, off, motor.period(r.randrange(1, 65408))) for _ in range(4)])
        assert q.says() == [x.turn for x in m]


def test_every_kind_of_answer():
    """all nibbles at all places, exponents 0 to 7, a motor that stands still"""
    values = [n * 0x111 for n in range(16)] + [e << 9 | 256 for e in range(8)] + [0, 1, 0x1FF, motor.NOTHING, motor.period(1e6), 0x0F0, 0xF0F, 0xA5A]
    for k in range(0, len(values), 4):
        q, m = fly(1200, "values", 3, escs=[motor.Motor(1200, turn=v) for v in values[k:k + 4]])
        assert q.says() == values[k:k + 4]


def understood(levels):
    """what the answer's 21 levels mean, worked out the long way"""
    code = {v: k for k, v in motor.GCR.items()}
    b = "".join(str(x ^ y) for x, y in zip(levels, levels[1:]))
    n = [code.get(b[i:i + 5]) for i in range(0, 20, 5)]
    return BROKEN if None in n or n[0] ^ n[1] ^ n[2] ^ n[3] != 15 else n[0] << 8 | n[1] << 4 | n[2]


def test_a_broken_answer_is_not_taken():
    """one or two bits turned over on the wire. The checksum has four bits, so a few pass, here as with everybody"""
    r, seen = random.Random("broken"), []
    for _ in range(10):
        def hit(levels, at=None):
            for k in at:
                levels[k] ^= 1
            return levels
        ats = [r.sample(range(3, 21), r.choice((1, 2))) for _ in range(4)]
        escs = [motor.any_motor(r, 1200, spoil=lambda x, at=at: hit(x, at)) for at in ats]
        want = [understood(hit(motor.answer(x.turn), at)) for x, at in zip(escs, ats)]
        q, _ = fly(1200, "broken", 3, escs=escs)
        assert q.says() == want
        seen += want
    assert seen.count(BROKEN) > 30


def test_a_dead_esc_harms_nobody():
    """one that never answers, one that answers every other time; the others go on, and the chip never waits"""
    q, m = fly(600, "dead", escs=[motor.Motor(600, mute=True), motor.Motor(600, turn=77), motor.Motor(600, spoil=lambda x: x[:9]), motor.Motor(600, turn=1234)])
    assert [x.wrong for x in m] == [[]] * 4 and len({len(x.frames) for x in m}) == 1
    assert [v for v in q.says()][0] == LOST and q.says()[1] == 77 and q.says()[2] in (LOST, BROKEN) and q.says()[3] == 1234


def test_the_strict_esc_refuses_the_slow_frame():
    """esc.py takes 488 clocks a bit: no DShot speed, 22 % longer than the slowest"""
    levels, m = esc.send(1000), motor.Motor(150, both_ways=False)
    for t, v in enumerate([0] + levels):
        m(t, v)
    assert not m.frames and m.wrong


# --- planted mistakes: the ESC or the answer shows each one ---------------------------------------

MISTAKES = {"a 1 is as short as a 0": ("out l0 tsr [2]", "out l0 1   [2]"), "a tick more in every bit": ("out l0 1  ", "out l0 1 [1]"),
            "the answer's first bit counts": ("resync [1]", "resync"), "the edge doesn't set the clock": ("l0 resync", "l0")}


@pytest.mark.parametrize("what", ["a 1 is as short as a 0", "a tick more in every bit", "the answer's first bit counts", "its own edges set the sender's clock", "the wire isn't turned over",
                                  "the sum isn't turned over", "the sampling clock is a frame's"])
def test_a_planted_mistake_is_noticed(what, monkeypatch):
    k = {}
    if MISTAKES.get(what):
        old, new = MISTAKES[what]
        assert quad.BITS.count(old) == 1
        monkeypatch.setattr(quad, "BITS", quad.BITS.replace(old, new))
    elif what == "its own edges set the sender's clock":
        monkeypatch.setattr(quad, "SENDER", quad.LISTENER)
    elif what == "the wire isn't turned over":
        k = {"escs": [motor.Motor(600, both_ways=False) for _ in range(4)]}
    elif what == "the sum isn't turned over":
        monkeypatch.setattr(quad, "TURNED", 0xFFFF)
    else:
        monkeypatch.setattr(quad, "SHARE", 1.0)
    q, m = fly(600, "mistake", 3, **k)
    assert any(x.wrong for x in m) or q.says() != [x.turn for x in m]
