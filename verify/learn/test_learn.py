"""Model learning: an algorithm that knows only the inputs draws a target's state machine from its answers.

See learn/README.md."""

import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from learn import machine as M, wrong_turns as W  # noqa: E402
from learn.tap import Chip, IDLE, R, Standard, TDI, TMS  # noqa: E402



@pytest.mark.parametrize("tdi", [0, 1])
def test_learner_draws_the_standard(tdi):
    """The learner's machine is compared with the exact one over all input sequences. Seeds 2 and 4 are ones
    that find every state; 1 and 3 stop 3 states short with TDI 1."""
    pytest.importorskip("aalpy")
    s = Standard(tdi)
    s.reset()
    exact = M.written(s.tap, lambda t, x: t.step(x, tdi), copy.deepcopy)
    learned, _ = M.of(Standard(tdi), seed=2)
    assert len(learned) == len(exact) == (136, 160)[tdi]
    assert M.difference(learned, exact) is None


@pytest.mark.parametrize("part", range(4))
def test_chip_answers_as_the_standard(part):
    """The complete tests of the standard's machine (2273 and 2828 states), every TDO compared."""
    _, tests = W.complete(part // 2)
    half = len(tests) // 2
    tests = sorted(tests)[half:] if part % 2 else sorted(tests)[:half]
    assert W.passes_all(Chip(), W.plan(tests))


def test_a_wrong_turn_is_seen():
    _, tests = W.complete(1)
    assert not W.passes_all(Chip(patch=W.turn("EXIT2-DR", 1, "IDLE")), W.plan(tests))


def test_tdo_is_released():
    """On an open-drain pin the target pulls TDO low only in SHIFT, so two targets can share the wire."""
    chip = Chip()
    b = chip.b
    b.write(R.eng(1, R.E_LANECFG), R.lane_cfg({1: {"oe", "od"}}))
    b.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(1, 1))
    state, low = "RESET", set()
    for tms, tdi in W.random_walk():
        chip.tdi = TDI * tdi
        chip.step(tms)                              # ends with TCK high, after the edge
        s = b.sim
        s.ui_in = IDLE | chip.tdi | TMS * tms
        s.clocks(80)
        state = W.jtag.NEXT[state][tms]
        if s.uio_oe & 1:
            low.add(state)
        assert not s.uio_oe & s.uio_out & 1
    assert low == {"SHIFT-DR", "SHIFT-IR"}
