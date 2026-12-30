"""Ordinary pins as an oscilloscope: does it measure what is there, and name what is wrong?"""

import pytest

from scope import STEPS, Scope, image  # isort: skip  (first: it sets the paths)
from copper import Wire
from doctor import Doctor
from patient import KINDS, patient, visit


def test_size():
    code, _ = image()
    assert len(code) <= 100


@pytest.mark.parametrize("i", range(14))
def test_patients(i):
    kind, word, x, _, ideal = visit("test", i)
    assert x["word"] == word or word == "rises too slowly" and x["word"] == "rises slowly", kind
    if ideal and kind in KINDS[1:2] + KINDS[4:]:                # (a pull-up is moved by the scope's own resistors)
        assert abs(x["high"] - ideal["high"]) < 0.06 and abs(x["low"] - ideal["low"]) < 0.06


def test_the_curve_only_rises():
    """A slow edge: the higher the voltage, the later it is seen, and the picture has no holes"""
    s = Scope(Wire([(0, 0), (4000, 1)], "curve", up=10e3, load=100e-12, period=9000))
    p = s.curve("rise", div=2)
    first = [next((j for j in range(64) if row >> j & 1), 64) for row in p.once]
    assert all(b <= a + 1 for a, b in zip(first, first[1:])) and len(set(first)) > 12
    assert all(not b & ~a for a, b in zip(p.once, p.always)) and len(p.once) == STEPS


def test_no_edge():
    s = Scope(patient("test", 3, "x")[2])
    assert s.curve("rise") is None and s.curve("free") is not None


def test_controls():
    """Who believes that a pin changes at half the supply measures wrong, and so does who doesn't wait for the slow voltage"""
    good, trust, hasty = (sum(abs(x["high"] - ideal["high"]) < 0.06 and abs(x["low"] - ideal["low"]) < 0.06 for x, ideal in (visit("test", i, **k)[2::2] for i in (4, 11, 18)))
                          for k in ({}, dict(trust=True), dict(settle=20)))
    assert good == 3 and trust < 3 and hasty < 3


def test_it_measures_its_own_parts():
    """Two boards with different pins and parts"""
    lags = [Doctor(Scope(Wire(None, b))).lag for b in ("a", "b")]
    assert all(80 < x < 400 for x in lags)


def test_no_odd_point():
    """What is seen above a level is also seen above every lower one, at each moment. (The first bench let the wire stand still while the host talked: 41 of 54
    pictures had an odd point, and it looked like a fault of the program)"""
    for board in "abc":
        s = Scope(Wire(None, board))
        for _ in range(2):
            p = s.curve("rise", chip="both")
            assert all((a & ~b).bit_count() <= 3 for rows in (p.once, p.always) for a, b in zip(rows, rows[1:]))
