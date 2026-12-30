import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import moment  # noqa: E402


def settled(**k):
    """The distances between the beats from 14 to 20 ms, in ns"""
    p = moment.Pair(**k)
    p.go(14e6)
    t = p.t[0]
    p.go(6e6)
    return p.apart(t)


@pytest.mark.parametrize("ns, ppm", [(5, (100, -100)), (250, (0, 0)), (500, (-80, 90))])
def test_two_crystals_and_a_cable(ns, ppm):
    x = settled(ns=ns, ppm=ppm, seed=1)
    assert len(x) > 30 and max(map(abs, x)) < 45 and abs(sum(x) / len(x)) < 6


def test_without_asking_how_far_it_is_the_cable_is_the_error():
    """the control: 1 ns more of cable is 1 ns more of error"""
    a, b = (settled(ns=ns, ppm=(30, -30), seed=1, way="one way") for ns in (100, 400))
    assert abs(sum(b) / len(b) - sum(a) / len(a) - 300) < 8


def test_unequal_wires_are_the_limit_of_the_method():
    """half of the difference stays, and no program at the ends can know it"""
    x = settled(ns=100, back=300, ppm=(20, -30), seed=1)
    assert abs(abs(sum(x) / len(x)) - 100) < 8


def test_the_bell_rings_at_both_ends_on_the_same_beat():
    assert moment.one((7, {}))[2]


def test_pulled_and_put_back():
    away, after = moment.holdover((0, 10))
    assert away < 1000 and after < 45


@pytest.mark.parametrize("seed, later", [(123, 5890), (124, 6147)])
def test_another_master_half_a_round_away(seed, later):
    """Here an earlier program stayed half a round apart for ever: each end saw the other's data for its beat"""
    assert moment.replaced((seed, later, True)) < 60


def test_a_spike_every_millisecond():
    out = moment.one((3001, dict(spikes=1.0)))
    assert out[0] < 200 and out[3] == 16


def test_size():
    assert len(moment.image()) <= 224
