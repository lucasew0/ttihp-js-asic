"""One of two chips loses its power and comes back: every path of what meet.py says. On the chips themselves: ../cable/study.py --what back"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import meet  # noqa: E402


def test_every_path():
    states, way, stuck = meet.walk()
    assert states > 20_000 and way is None and stuck == []


def test_how_long_to_wait():
    """The program waits five ticks. Four are not enough"""
    assert meet.walk(ticks=4)[1]


@pytest.mark.parametrize("idea", ["sign", "answer"])
def test_without_a_sign_they_never_find_each_other(idea):
    assert meet.walk(without=idea)[2]


def test_nobody_begins_anew_for_nothing():
    """As in the second version of the program: its first messages were lost when the cable was pulled just then"""
    assert "the other end did not" in meet.walk(without="sure")[1][-1]


def test_a_chip_that_is_back_at_once():
    """Whoever could load a chip while an old frame is still on the way would break it"""
    assert meet.walk(without="off")[1]
