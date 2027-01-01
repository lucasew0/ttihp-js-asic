"""Idea 123 STEADY: a per-lane input spike filter. Lane 0 reads uio0 by default, and the copy exposes
engine 0's filtered input on the top output lin0, so these tests drive uio0 and watch lin0 bit 0.

The input passes two synchroniser flops before the engine, so lin0 lags the pin by a constant; the tests
check properties that do not depend on that constant: a short pulse never changes lin0 at all, a lasting
change does reach it, and with the filter off even a one-clock pulse shows up (so the suppression is real)."""

import os
import sys

import pytest

sys.path[:0] = [os.path.dirname(__file__)]
from design import CHIP, TOP                      # noqa: E402
from lib.board import Board                       # noqa: E402
from braavos import regs as R                     # noqa: E402
from model import Lane                            # noqa: E402

FILT = R.eng(0, R.E_FILT)


@pytest.fixture(scope="module")
def b():
    return Board(CHIP, TOP, ena=1, uio_in=0x00)


def set_filt(b, lanes, length):
    b.write(FILT, [R.filt_cfg(lanes, length)])


def drive(b, levels):
    """Drive uio0 with each level for one clock; return lin0 bit 0 after each clock."""
    out = []
    for lv in levels:
        b.sim.uio_in = lv & 1
        b.clock(1)
        out.append(b.sim.lin0 & 1)
    return out


def settle(b, level, n=24):
    drive(b, [level] * n)


@pytest.mark.parametrize("length", [1, 2, 3, 5, 7])
@pytest.mark.parametrize("base", [0, 1])
def test_a_short_pulse_is_ignored(b, base, length):
    set_filt(b, [0], length)
    settle(b, base)
    for width in range(1, length + 1):
        seq = [1 - base] * width + [base] * (length + 4)
        seen = drive(b, seq)
        assert all(v == base for v in seen), (base, length, width, seen)


@pytest.mark.parametrize("length", [1, 3, 7])
@pytest.mark.parametrize("base", [0, 1])
def test_a_lasting_change_gets_through(b, base, length):
    set_filt(b, [0], length)
    settle(b, base)
    seen = drive(b, [1 - base] * (length + 8))
    assert seen[-1] == 1 - base, (base, length, seen)


@pytest.mark.parametrize("length", [2, 5])
def test_a_pulse_one_longer_than_the_filter_gets_through(b, length):
    set_filt(b, [0], length)
    settle(b, 0)
    seen = drive(b, [1] * (length + 1) + [0] * (length + 6))
    assert any(v == 1 for v in seen), (length, seen)


def test_without_the_filter_even_a_one_clock_pulse_shows(b):
    """Control: with the filter off, a single-clock pulse reaches lin0, so the suppression above is real."""
    set_filt(b, [], 0)                 # disabled
    settle(b, 0)
    seen = drive(b, [1] + [0] * 8)
    assert any(v == 1 for v in seen), seen


def test_the_model_matches_for_a_random_stream(b):
    """lin0 equals model.py exactly, clock for clock. The only offset is the two synchroniser flops on
    the pin (d = 2): lane_in on clock n is uio0 from clock n-2. lin0 of an enabled lane is the registered
    filtered value after that edge, so it is model.py's value after stepping that input."""
    import random
    rng = random.Random(123)
    length = 4
    d = 2                                  # the two input synchroniser flops, nothing more
    set_filt(b, [0], length)
    settle(b, 0)
    stim = [rng.randint(0, 1) for _ in range(400)]
    hw = drive(b, stim)
    lane = Lane()
    lane.val = 0                           # the hardware was settled at 0 by settle() above
    pred = []
    for i in range(len(stim)):
        raw = stim[i - d] if i - d >= 0 else 0
        lane.step(raw, True, length)
        pred.append(lane.val)
    # skip only the first d clocks, where the pre-settle history differs; the rest must match exactly
    assert pred[d:] == hw[d:], [(i, stim[i], pred[i], hw[i]) for i in range(d, len(hw)) if pred[i] != hw[i]][:8]
