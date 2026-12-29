"""One wrong clock edge on the JTAG port: does it find its way back, does it follow the standard meanwhile, and what is left in a register? See tapglitch.py."""

import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import tapglitch as G  # noqa: E402
from protocols import jtag  # noqa: E402

PRE = jtag.reset() + G.USER
AFTER = G.WRITE + G.ones(5) + G.READ_ID + G.read_user()
STEPS = PRE + AFTER
TO_ID = len(STEPS) - len(G.read_user())


@pytest.mark.parametrize("kind", ("lose", "double"))
def test_every_edge_of_a_write(kind):
    """The chip answers like the model at every clock, and five ones bring it back: it reads out its ID"""
    for k in range(len(G.WRITE)):
        line, _ = G.drive(STEPS, kind, len(PRE) + k)
        assert line == G.model(STEPS, kind, len(PRE) + k)[0], k
        assert G.last_dr(STEPS[:TO_ID], line[:TO_ID]) == G.IDCODE, k


def resets(state, n):
    """Do n ones reset the chip from that state? BYPASS is selected first, so that only a true reset gives the ID"""
    s = jtag.reset() + jtag.scan("IR", jtag.bits(0xF, 4)) + G.path("IDLE", state) + G.ones(n) + G.READ_ID
    return G.last_dr(s, G.drive(s)[0]) == G.IDCODE


def test_five_ones_reset_from_everywhere_and_four_do_not():
    """Four ones are the control: they fail from the six states that are farthest away"""
    assert all(resets(s, 5) for s in jtag.STATES)
    assert {s for s in jtag.STATES if not resets(s, 4)} == {f"{a}-{b}" for a in ("CAPTURE", "SHIFT", "PAUSE") for b in ("IR", "DR")}


@pytest.mark.parametrize("n, works", ((5, False), (6, True)))
def test_a_reset_that_loses_an_edge_itself(n, works):
    start = PRE + G.WRITE[:8]                             # in the middle of a shift
    s = start + G.ones(n) + G.READ_ID
    assert {G.last_dr(s, G.drive(s, "lose", len(start) + k)[0]) == G.IDCODE for k in range(n)} == {works}


def test_the_reset_itself_writes_a_half_shifted_register():
    """The standard's, not the chip's: no way out of SHIFT-DR avoids UPDATE-DR, so a reset in the middle of a write leaves a broken value"""
    assert "RESET" not in G.ways_out()
    broken = 0
    for n in range(16):
        s = PRE + G.WRITE[:3 + n] + G.ones(5) + G.read_user()
        line = G.drive(s)[0]
        assert line == G.model(s)[0]
        broken += G.last_dr(s, line) not in (G.OLD, G.NEW)
    assert broken == 15


def test_what_the_probe_can_notice():
    """Without an accident the judge is content; with one, the chip and the model leave the same value and the same answer"""
    r = random.Random(78)
    for _ in range(50):
        new, old = r.getrandbits(16), r.getrandbits(16)
        assert G.outcome(new, old, 1, None, 0) == (new, True)
    for kind in ("lose", "double"):
        for k in range(len(G.WRITE)):
            assert G.outcome(G.NEW, G.OLD, 1, kind, k, G.drive) == G.outcome(G.NEW, G.OLD, 1, kind, k)


@pytest.mark.parametrize("width", (3, 10))
def test_a_very_short_second_pulse(width):
    """From three clocks (50 ns) on, a pulse is a full edge"""
    for k in range(0, len(G.WRITE), 3):
        assert G.drive(STEPS, "runt", len(PRE) + k, width)[0] == G.model(STEPS, "double", len(PRE) + k)[0]


def test_a_shorter_pulse_is_an_edge_with_the_levels_of_this_step_or_the_next():
    """TMS and TDI are read up to three clocks after the rise, as with any hold time"""
    for k in range(0, len(G.WRITE), 2):
        at = len(PRE) + k
        (a, b), (c, d) = STEPS[at], STEPS[at + 1]
        line = G.drive(STEPS, "runt", at, 1)[0]
        assert any(line == G.model(STEPS[:at + 1] + [second] + STEPS[at + 1:])[0][:at + 1] + G.model(STEPS[:at + 1] + [second] + STEPS[at + 1:])[0][at + 2:]
                   for second in ((a, b), (a, d), (c, d))), k
