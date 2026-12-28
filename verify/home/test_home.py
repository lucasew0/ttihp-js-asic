"""Does a receive program find its way back, from any inner state and after an accident on the wires? See home.py."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import home  # noqa: E402

GOOD = [n for n in home.PROGRAMS if n not in ("serial", "PS/2, before")]
KINDS = [*home.ACCIDENTS]


def run(name, what, n, seed=99):
    return sorted(home.work((name, what, seed, n, 0, 1))[2].elements())


@pytest.mark.parametrize("name", GOOD)
def test_any_state(name):
    for engine in home.PROGRAMS[name].engines:
        assert run(name, engine, 60)[-1] < home.LONG


@pytest.mark.parametrize("what", KINDS)
@pytest.mark.parametrize("name", [n for n in home.PROGRAMS if n != "PS/2, before"])
def test_accident(name, what):
    assert run(name, what, 30)[-1] <= 3


def test_control():
    """A count that nothing puts right: in the serial program for ever, in the old PS/2 program until a shifted start bit happens to fit"""
    assert run("serial", 0, 20)[-1] == home.LONG
    assert run("PS/2, before", 0, 20)[-1] == home.LONG
    assert run("PS/2, before", "lost pulse", 20)[-1] > 3


def test_door():
    """The door sets what it says and nothing else"""
    b = home.PROGRAMS["serial"].board()
    b.put(0, x_reg=77, y_reg=12, rx_cnt=5)
    assert b.read(home.R.eng(0, home.R.E_YCNT)) == 12 << 8 | 5
