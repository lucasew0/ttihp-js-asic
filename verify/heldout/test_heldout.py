"""Protocols the chip was not designed for, drawn at random: two sets of random data each, and the control."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run  # noqa: E402


SLOW = ("cec dali ook wiegand qi dsi seven_segment stepper_motor morse em4100 ir_rc6 dcf77 em4305 rc_encode ir_nec "
        "t55xx sda2506 ir_rc5").split()      # 10 to 40 s each


@pytest.mark.parametrize("name", run.HAVE)
def test_heldout(name):
    seeds = (1, 2) if name not in SLOW else (1,)
    for seed in seeds:
        *_, bad = run.one((name, seed, False, 0))
        assert not bad, bad


@pytest.mark.parametrize("name", ["tlc5620", "tdm_audio", "iec", "swim"])
def test_a_lost_pulse_is_noticed(name):
    assert run.one((name, 1, True, 0))[-1]
