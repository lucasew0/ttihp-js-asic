"""python -m pytest spikes: every 5th moment. `python spikes/bus.py` does every one."""

import random

import pytest

import bus
from bus import SCL, SDA, board, count, message, play, words

SPIKE = 3                                                   # clocks: 50 ns, what the I2C specification asks a fast device to ignore


def bad(result):
    return {line: sum(map(len, b.values())) for line, (n, b) in result.items()}


@pytest.mark.parametrize("program", ("target", "controller"))
def test_one_spike_anywhere(program):
    assert bad(count(program, True, SPIKE, 5)) == {"SCL": 0, "SDA": 0}


def test_control_without_the_filter():
    r = bad(count("target", False, SPIKE, 5))
    assert r["SCL"] > 300 and r["SDA"] > 80                 # of 463 moments
    assert bad(count("controller", False, SPIKE, 5))["SDA"] > 5


def test_control_a_longer_pulse_is_no_spike():
    assert bad(count("target", True, 6, 5))["SCL"] > 50


@pytest.mark.parametrize("hold", (0, 20, 60, 300, 900, 1200))
def test_many_spikes(hold):
    """One every 200 ns or so on either line, whenever the data changes between two clock pulses; at the latest moment allowed (1200) one every 2 us."""
    rng, b = random.Random(hold), board(True)
    gap = 100 if hold == 1200 else 12
    for _ in range(25):
        data = rng.getrandbits(8)
        wave, reads = message(data, hold, rng.uniform(0, 17))
        spikes, t = [], rng.randrange(20, 20 + gap)
        while t < len(wave) - 10:
            spikes.append((t, rng.choice((SCL, SDA)), rng.randint(1, SPIKE)))
            t += rng.randrange(gap, 2 * gap)
        assert play(b, wave, reads, *spikes) == [0, 0]
        assert words(b) == [data]


def test_a_target_that_does_not_hear_its_name():
    """The filter must not make a target answer for others."""
    b = board(True)
    address, bus.target.ADDRESS = bus.target.ADDRESS, 0x51
    try:
        wave, reads = message(0x33)
    finally:
        bus.target.ADDRESS = address
    assert play(b, wave, reads) == [1, 1] and words(b) == []
