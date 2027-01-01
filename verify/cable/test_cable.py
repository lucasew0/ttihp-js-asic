"""Two chips on a cable that nobody has looked at: see cable.py"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import study  # noqa: E402
from cable import image  # noqa: E402
from link import OPEN, Link, Talk  # noqa: E402


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("what", ["plug", "pull", "cut"])
def test_random_cable(what, seed):
    _, _, right, more = study.one((what, seed, None))
    assert right, more


def test_one_wire_is_enough():
    link = Link((OPEN, OPEN, 3, OPEN), (OPEN, 3, OPEN, OPEN))
    t = Talk(link, 1)
    t.go(600_000)
    assert t.finish() and min(t.right()[1]) > 10 and link.sim.fights == 0


def test_flood():
    """Four good wires, the chips make up the messages: at least 1.3 Mbit/s each way, 0.5 without fetch ahead (more with room for
    eight messages, before the program learned what to do when the other end begins anew)"""
    least = 0.5e6 if os.environ.get("CABLE_SLOW") else 1.3e6
    link = Link(flood=True)
    link.clocks(1_500_000)
    before, n = [e.var("IN") for e in (link.a, link.b)], link.n
    link.clocks(600_000)
    after = [e.var("IN") for e in (link.a, link.b)]
    assert all((y - x) * 32 / ((link.n - n) / 60e6) > least for x, y in zip(before, after))
    assert link.a.speeds() == [1] * 4


@pytest.mark.parametrize("without,what,seeds", [("return", "cut", 4), ("check", "plug", 4)])
def test_control(without, what, seeds):
    """The same program without one of its ideas loses or spoils something"""
    assert not all(study.one((what, s, without))[2] for s in range(seeds))


@pytest.mark.parametrize("seed", (2000, 2007, 2038, 2041))
def test_an_end_loses_its_power(seed):
    _, _, right, more = study.one(("back", seed, None))
    assert right, more


def test_a_new_one_that_nobody_listens_to():
    """Control: the program as it was before did not notice that the other end had begun anew"""
    assert not any(study.one(("back", s, "bell"))[2] for s in (0, 1))


def test_size():
    assert image(0)[3] <= 512
