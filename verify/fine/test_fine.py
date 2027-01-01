"""One pin in steps finer than a clock (fine.patch): lane input 21, register LATE"""

import random

import pytest

import cells
import double
import proofs
import ruler
from lib.prove import Counterexample
from line import CLOCK, Line, corner


def test_proofs():
    assert proofs.top() == 165
    with pytest.raises(Counterexample):
        proofs.top(1)


@pytest.mark.parametrize("k", [-1, 0, 1])
def test_the_model_of_the_delay_is_the_verilog(k):
    line, got = Line(k, spread=0), cells.measured(k)
    gate = corner(k)[1]
    assert len(got) == 64
    for steps, (up, down, swing) in enumerate(got):
        a, b = (x - 1.5 * g for x, g in zip(line.late(steps), gate))                    # the model counts 1.5 more gates, in front of the delay
        assert abs(up - a) < 0.01 and abs(down - b) < 0.01 and abs(swing - up - down) < 0.02


@pytest.mark.parametrize("k", [-1, -0.9, -0.5, 0, 0.5, 1])
def test_the_chip_knows_its_own_steps(k):
    """From 512 swings of six settings to all 64 delays, to half a nanosecond at worst, also where a swing is too fast for an engine"""
    for seed in range(20):
        line, clock = Line(k, seed), random.Random(seed)
        swings = []
        for s in ruler.SETTINGS:
            f = CLOCK / sum(line.late(s))
            swings.append(round(ruler.SWINGS / min(f, 1 - f) + clock.uniform(-1, 1)))
        for falls in (0, 1):
            told = ruler.delays(swings, falls)
            true = [line.late(s)[falls] - line.gates[falls] for s in range(64)]
            assert max(abs(x - y) for x, y in zip(told, true)) < 0.8, (k, seed)


@pytest.mark.parametrize("i", range(4))
def test_a_cable_to_the_width_of_a_hand(i):
    """Any protocol, any chip between the corners: 1.7 m a clock, here 10 cm"""
    r = random.Random(f"test/{i}")
    metres = r.uniform(0.5, 30)
    numbers, idle, _ = ruler.one("test", i, metres, r.uniform(-1, 1))
    assert abs(ruler.flight(numbers, idle) / 10 - metres) < 0.1


def test_a_cold_chip_that_did_not_measure_itself():
    """Control: the same looks, but the swings of a chip at room temperature"""
    (swings, own, far), idle, _ = ruler.one("test", 9, 7.5, -1)
    warm = [round(ruler.SWINGS / (CLOCK / sum(Line(0).late(s)))) for s in ruler.SETTINGS]
    assert abs(ruler.flight((swings, own, far), idle) / 10 - 7.5) < 0.1
    assert abs(ruler.flight((warm, own, far), idle) / 10 - 7.5) > 0.2


@pytest.mark.parametrize("i", range(3))
def test_sixty_megabits(i):
    late, blur, k, steps, width, tuned, plain = double.one(i)
    assert tuned == 3
