"""Every path of the link's rules, and the rules beside the chips"""

import collections
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import study  # noqa: E402  (first: it sets the paths)
import speeds  # noqa: E402
from rules import Model, walk  # noqa: E402

WAYS = pytest.mark.parametrize("who", ["ask", "answer"])


@WAYS
def test_every_path(who):
    states, _, wrong, stuck = walk(Model(who))
    assert states > 7000 and wrong is None and stuck == []


@WAYS
def test_numbers(who):
    """The program takes the upper half of the numbers for old ones: that needs four times as many as messages under way, as it has"""
    assert walk(Model(who, m=7))[2] and walk(Model(who, m=5, old=4))[2:] == (None, [])


@WAYS
def test_controls(who):
    """Giving up while something is still on the way: an old message is taken for a new one. A message that is not given back: stuck"""
    assert "message -8" in walk(Model(who, patient=False))[2][-1]
    assert walk(Model(who, without="return"))[3]


def test_which_message_has_arrived():
    """The comparison of the number matters only where two answering pins hear the same question"""
    for who in ("ask", "answer"):
        for pins in ((1, 1), (2, 1), (1, 2)):
            assert bool(walk(Model(who, pins, without="compare"))[2]) == (who == "answer" and pins == (1, 2))


def test_speeds():
    """Every path of the speed rules. As first published, a lost "slower" made a wire faster, in the end speed 0"""
    assert {n: set(speeds.walk(n)[1]) for n in ("first", "zero", "above")} == {
        "first": {"faster although the ceiling is not above", "speed 0"}, "zero": {"faster although the ceiling is not above"}, "above": set()}


def test_speeds_on_the_chip():
    assert study.one(("steered", 0, None))[2] == "right"
    assert "faster from 2, and the ceiling is 4" in study.one(("steered", 0, "ceiling"))[2]


@pytest.mark.parametrize("what,seed", [("plug", 1), ("pull", 2), ("cut", 111), ("busy", 0), ("noisy", 1)])
def test_chips_keep_to_the_rules(what, seed):
    _, _, verdict, visits, met, _ = study.one((what, seed, None))
    assert verdict == "right" and visits > 2000
    for who, m in zip(("ask", "answer"), met):
        kinds = collections.Counter()
        walk(Model(who), kinds=kinds)
        assert set(m) <= set(kinds) | {"not clear"}


@pytest.mark.parametrize("text, n", [("st r0, [r3]", 1), ("cmpi r1, 4", 1), ("andi r3, 3", 0)])
def test_an_instruction_less(text, n):
    """Such an instruction left out (`n` of the same come before it): the model objects"""
    at = sorted(a for a, t in study.follow.places().items() if t == text)[n]
    assert study.nop((at, 1))[1]
