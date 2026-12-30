"""One of two chips loses its power and comes back: see back.py and meet.py"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import back  # noqa: E402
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


@pytest.mark.parametrize("who", [0, 1])
def test_the_same_moment(who):
    apart, same = back.moment(1, who)
    assert apart < 30 and same


@pytest.mark.parametrize("seed, who", [(0, 1), (3, 0)])
def test_never_twice_loses_one_word_at_most(seed, who):
    assert back.never(seed, who)[0]
