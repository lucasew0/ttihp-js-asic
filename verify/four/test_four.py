"""python -m pytest four. More groups, and faster ones: python four/run.py"""

import pytest

import four


@pytest.mark.parametrize("i", range(6))
def test_four_at_once(i):
    lanes = four.draw("test", i, (70, 700))
    found = four.play(lanes)
    assert [why for why, _ in found] == [None] * 4
    for e in range(4):                          # beside the others an engine does what it does alone, half clock for half clock
        assert four.play(lanes, only=e)[e] == found[e]


@pytest.mark.parametrize("i", range(4))
def test_control(i):
    """A pulse that gets lost on one lane is noticed there, and nowhere else"""
    lanes = four.draw("test", i, (70, 700))
    found, spoiled = four.play(lanes), four.play(lanes, spoil=i)
    assert spoiled[i][0]
    assert all(spoiled[e] == found[e] for e in range(4) if e != i)
