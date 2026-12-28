"""Two devices that nobody described, and the go-between that is worked out for them. study.py runs hundreds of pairs."""

import os
import random
import sys

import pytest

pytest.importorskip("aalpy")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from bridge.ask import learn, same  # noqa: E402
from bridge.check import check  # noqa: E402
from bridge.refine import bridge  # noqa: E402
from bridge.strangers import LISTENERS, TALKERS  # noqa: E402
from bridge.study import drawn, spoiled  # noqa: E402
from bridge.walker import Bridge  # noqa: E402

SURE_T, SURE_L = (1, 2, 4, 5), (1, 3, 4, 5, 6, 7, 8)            # those that can tell a repeat from something new


def test_learned_right():
    for group, talker in ((TALKERS, True), (LISTENERS, False)):
        for d in group:
            assert same(learn(d, talker)[0], d, talker)


def test_every_pair_on_a_clean_line():
    for t in TALKERS:
        for l in LISTENERS:
            assert check(bridge(t, l, False)[0], t, l, False)[1] == ""


def test_every_pair_on_a_bad_line():
    """A plan that survives every loss at every moment, or the proof that there is none"""
    for i, t in enumerate(TALKERS):
        for j, l in enumerate(LISTENERS):
            tab = bridge(t, l, True, limit=6000)[0]
            if i in SURE_T and j in SURE_L:
                assert check(tab, t, l, True)[1] == ""
            else:
                assert tab is None


@pytest.mark.parametrize("i, j, loss, serial", [(1, 1, 0, 0), (0, 0, 0, 1), (7, 6, 0, 0), (2, 3, .1, 1), (4, 8, .1, 0), (5, 1, .2, 1)])
def test_on_the_chip(i, j, loss, serial):
    t, l = TALKERS[i], LISTENERS[j]
    b = Bridge(bridge(t, l, loss > 0)[0], t, l, 400 + 10 * i + j, loss=loss, serial_talker=serial)
    assert b.run(25) == ""
    assert b.taken == b.given[:len(b.taken)] and (b.spi.lost + b.serial.lost > 10) == (loss > 0)


def test_learns_again_where_the_plan_goes():
    """Of these two talkers the first questions leave a wrong picture; trying the plan shows it"""
    for i in (106, 125):
        t, l = drawn("T", i), drawn("L", 103)
        assert not same(learn(t, True)[0], t, True)
        tab, rounds, _ = bridge(t, l, True)
        assert rounds > 1 and check(tab, t, l, True)[1] == ""


def test_unknown_answer_stops_the_chip():
    """A device that says something it never said before gets no more bytes, and the host hears of it"""
    t, l = TALKERS[2], LISTENERS[1]
    tab = [(a, {k: v for k, v in r.items() if k != ("EMPTY",)}) for a, r in bridge(t, l, True)[0]]
    b = Bridge(tab, t, l, 7)
    assert "unknown answer" in b.run(50, 400_000) and b.taken == b.given[:len(b.taken)]


def test_checker_against_chip():
    """What the checker calls right runs right; most of what it calls wrong goes wrong within 30 bytes"""
    got = [r for r in map(spoiled, random.Random(47).sample(range(1000, 2000), 8)) if r]
    assert ("right", "wrong") not in got and ("wrong", "wrong") in got
