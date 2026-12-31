"""How soon may a device speak again? The time worked out from the machine code, and what the Verilog does"""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import soon  # noqa: E402  (first: it sets the paths)
from pause import Moments, limit  # noqa: E402
from phone import talker  # noqa: E402
from soon import NoLimit, Program, programs  # noqa: E402

from braavos.byteasm import assemble  # noqa: E402

MOST = dict(screen=2420, sing=2610, nfc=5190, shout=3140)               # clocks: 41, 44, 87 and 53 us
PORTS = dict(STATUS1=soon.STATUS1, RX1=soon.RX1, CTRL1=soon.CTRL1)


def small(text, **k):
    code, names = assemble(text, origin=0, consts=PORTS)
    return Program(code, names, **k)


LOOK = "main: in r1, STATUS1\n andi r1, 0x20\n beq main\n in r1, RX1\n"


def test_by_hand():
    """It has just looked and seen nothing: 5 + 5, then 8 + 5 + 5 + 8, and the times at both ends. Or it is still busy with an earlier word"""
    assert small(LOOK + " b main\n", restarts=False).longest(1)[0] == 5 + 5 + 8 + 5 + 5 + 8 + 2 * soon.SEEN + 12 + 1          # (1: the host's)
    slow = LOOK + " ldi r2, 9\nmore: addi r2, r2, -1\n bne more\n b main\n"
    assert small(slow, restarts=False, turns=dict(more=9)).longest(1)[0] == 5 + 9 * 10 + 5 + 26 + 2 * soon.SEEN + 12 + 3


def test_what_has_no_limit():
    with pytest.raises(NoLimit):
        small(LOOK + "ever: b ever\n", restarts=False).longest(2)
    with pytest.raises(NoLimit):
        small(LOOK + "more: addi r2, r2, -1\n bne more\n b main\n", restarts=False).longest(2)         # nobody said how often


def test_every_program_every_length():
    seen = set()
    for i in range(60):
        lesson = talker("lengths", i)[1]
        kind = lesson.p.count, bool(lesson.listen)
        if kind not in seen:
            seen.add(kind)
            for name, p in programs(lesson):
                assert p.longest(lesson.p.count)[0] <= MOST[name], (name, kind)
    assert len(seen) >= 7


@pytest.mark.parametrize("kind", ("screen", "shout", "nfc", "sing"))
@pytest.mark.parametrize("i", (15, 22))
def test_heard_at_every_moment(kind, i):
    at = Moments(kind, "q88", i, step=997)
    pause = limit(kind, at.t.lesson) * soon.CLOCK_NS
    assert all(at.twice(k, pause) for k in range(len(at.states)))


@pytest.mark.parametrize("kind, change", (
    ("nfc", ("put:    jal  r7, poll ", "        jal  r7, poll\nput:    nop ")),
    ("sing", ("marks:  jal  r6, poll\n", "marks:  nop\n"))))
def test_and_when_it_looks_away(kind, change):
    """the controls: the programs as they were at these places. 20 us are not enough then"""
    at = Moments(kind, "q88", 15, dict({kind: [change]}), step=397)
    assert not all(at.twice(k, 20e3) for k in range(len(at.states)))
