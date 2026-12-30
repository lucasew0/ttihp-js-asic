import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import order  # noqa: E402

KINDS = (("echo", 5), ("echo", 1))
WORDS = [("give", 0, v) for v in range(1, 7)]
WAITING = [("line", 0)] * 3


def sweep(chip, first, byte, start, width, then=()):
    """The host's first operation at `width` clocks, one after the other: at which of them does no order explain what happened?"""
    m = order.Meeting(chip)
    return [d for d in range(start, start + width) if order.verdict(m, KINDS, [(d, 2, first), *then], byte) != "fine"]


def test_random_meetings():
    m = order.Meeting()
    assert [s for s in range(150) if order.judge(m, s) != "fine"] == []


def test_a_known_history_and_a_wrong_answer():
    """the rules alone: one word through the queue, and the same story with another word"""
    echo = (("echo", 1),) * 2
    host = [(100, 110, ("give", 0, 9), None), (300, 310, ("get", 0), 9)]
    assert order.explain(echo, host, [(0, 10, ("halt",), 0)])[0]
    assert not order.explain(echo, [host[0], (*host[1][:3], 8)], [(0, 10, ("halt",), 0)])[0]
    # nothing at all may have come back if it is asked at once, but not if the engine had the time
    ask = ("status", 0), 1 << 4
    assert order.explain(echo, [host[0], (111, 121, *ask), (300, 310, ("get", 0), 9)], [(0, 10, ("halt",), 0)])[0]
    assert not order.explain(echo, [host[0], (200, 210, *ask), (300, 310, ("get", 0), 9)], [(0, 10, ("halt",), 0)])[0]


@pytest.mark.parametrize("name, first, byte, start, width", [
    ("queue", ("give", 0, 9), WORDS, 100, 100), ("flag", ("flags", 0, 0x200), WAITING + [("give", 0, 1)] + [("level", 0)] * 3, 60, 40)])
def test_planted_faults_of_one_clock(name, first, byte, start, width):
    """They strike on one clock in 80 or more: found there and nowhere else, and the real chip has no such place"""
    found = sweep(order.planted(name), first, byte, start, width)
    assert 1 <= len(found) <= 2
    assert sweep(order.CHIP, first, byte, start, width) == []


@pytest.mark.parametrize("name", ["ahead", "bus"])
def test_planted_faults_that_random_meetings_find(name):
    m = order.Meeting(order.planted(name))
    assert any(order.judge(m, s) != "fine" for s in range(20))


START = dict(first=("ctrl", 0x100), byte=[("line", v) for v in (1, 0, 1, 0, 1)] + [("halt",), ("line?",)], start=60, width=50, then=[(400, 5, ("runs",))])


def test_a_start_that_meets_the_halt():
    """The fault: on one clock the chip says that it runs and never does again. The repaired chip has no such clock."""
    assert len(sweep(order.CHIP, **START)) == 1
    assert sweep(order.repaired(), **START) == []


def test_the_way_around_it():
    """On a chip without the repair: write a stop first, then the start. No clock is left on which it goes dead."""
    then = [(0, 2, ("ctrl", 0x100)), (400, 5, ("runs",))]
    assert sweep(order.CHIP, **{**START, "first": ("ctrl", 0x200), "start": 0, "width": 110, "then": then}) == []


def lost_with_reset(chip):
    """A start with reset (0x500) at each of 60 clocks around the halt: at which of them does the program not begin again?"""
    b = order.Board(chip, order.TOP, uio_in=0xFF, ena=1)
    b.write(0, order.byteasm("li r1, 0x90\nld r2, [r1]\naddi r2, r2, 1\nst r2, [r1]\nli r3, 30\nwaste: addi r3, r3, -1\nbne waste\nhalt")[0])
    b.write(0x90, [0])
    fresh, lost, ctrl = b.sim.snapshot(), [], order.R.glob(order.R.G_CTRL)
    for gap in range(140, 200):
        b.sim.restore(fresh)
        b.half = 5
        b.write(ctrl, [0x100])
        b.half = 2
        b.clock(gap)
        b.write(ctrl, [0x500])
        b.half = 5
        b.clock(800)
        if b.read(0x90) != 2:
            lost.append(gap)
    return lost


def test_a_start_with_reset_that_meets_the_halt():
    """The second fault, one clock earlier, which the rules above do not know: they never draw a reset"""
    assert len(lost_with_reset(order.CHIP)) == 1
    assert lost_with_reset(order.repaired()) == []
