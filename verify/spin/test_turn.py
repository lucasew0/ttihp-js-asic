"""The position kept by the bit-engine itself (turn.py), against the steps the wheel really made and against quad.py."""

import random

import pytest

import quad
import turn
from turn import Wheel

FASTEST = 4             # clocks a step, 15 million steps a second at 60 MHz


def motion(seed, shortest, n=600):
    r, d, steps = random.Random(seed), 1, []
    for _ in range(n):
        d = -d if r.random() < 0.1 else d
        steps.append((d, shortest if r.random() < 0.8 else r.randint(shortest, 40)))
    return steps


@pytest.mark.parametrize("code", range(4))
def test_zero_is_where_the_wheel_stands_at_the_start(code):
    w = Wheel(code)
    assert w.position() == 0
    w.turn([(-1, 50)])
    assert w.position() == -1


def test_at_full_speed_both_ways_while_nobody_reads():
    w = Wheel()
    w.turn([(1, FASTEST)] * 1000)
    assert w.position() == 1000
    w.turn([(-1, FASTEST)] * 2300)
    assert w.position() == -1300


@pytest.mark.parametrize("seed", range(20))
def test_random_turns(seed):
    w, steps = Wheel(seed % 4), motion(seed, FASTEST)
    w.turn(steps)
    assert w.position() == sum(d for d, _ in steps) == quad.decode(quad.Encoder(start=quad.CYCLE[0]).trace(steps))["position"]


def test_the_position_is_right_while_it_turns():
    w, n = Wheel(), 0
    for _ in range(20):
        w.turn([(1, FASTEST)] * 50)
        n += 50
        assert w.position() == n


@pytest.mark.parametrize("length", range(1, 7))
def test_a_spike_on_one_wire_leaves_nothing_behind(length):
    r, w, n = random.Random(length), Wheel(), 0
    for _ in range(200):
        d = r.choice((1, -1))
        w.turn([(d, r.randint(12, 30))])
        n += d
        w.pins(w.code ^ r.choice((1, 2)))
        w.b.clock(length)
        w.pins(w.code)
        w.b.clock(r.randint(12, 30))
    assert w.position() == n


def test_past_the_end_of_sixteen_bits():
    w = Wheel()
    w.turn([(1, 5)] * 33000)
    assert w.position() == 33000 - 65536


def test_a_wheel_that_turns_too_fast_is_lost():
    w = Wheel()
    w.turn([(1, 2)] * 1000)
    assert w.position() != 1000


@pytest.mark.parametrize("old, new", [
    ("        ld   x 255", "        nop"),                # X stops at 0
    ("        ld   y 255", "        nop"),
    ("m10:    jmp  y-- s10", "m10:    jmp  y-- s11"),     # one way back leads to the wrong place
    ("jmp  pin l0 m10", "jmp  pin l0 s10"),               # one step back isn't counted
])
def test_a_wrong_program_is_noticed(monkeypatch, old, new):
    assert old in turn.FOLLOW
    monkeypatch.setattr(turn, "FOLLOW", turn.FOLLOW.replace(old, new))
    w, steps = Wheel(), motion("wrong", 8)
    w.turn(steps + [(1, 8)] * 300 + [(-1, 8)] * 700)
    assert w.position() != sum(d for d, _ in steps) - 400
