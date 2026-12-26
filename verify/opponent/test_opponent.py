"""How bad a line do the receive programs stand? One step less is proved for every line, one step more is lost, on the Verilog too."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from game import Game, R  # noqa: E402
from programs import JOBS  # noqa: E402
from replay import right  # noqa: E402

# (program, jitter it stands, drift of every cell at the same time), in steps of the line's grid: 1/8 clock for Ethernet, else a clock
LIMITS = [("ethernet", 4, 0), ("ethernet", 3, 1), ("ethernet", 0, 4), ("usb", 9, 0), ("usb", 6, 1), ("usb", 0, 2),
          ("uart", 14, 0), ("uart", 0, 3)]


@pytest.mark.parametrize("name,jitter,drift", LIMITS)
def test_every_line_within_the_limit_is_read(name, jitter, drift):
    lost, states = Game(*JOBS[name], jitter, drift).play()
    assert lost is None and states > 10_000


@pytest.mark.parametrize("name,jitter,drift", LIMITS)
def test_one_step_more_is_lost_on_the_verilog_too(name, jitter, drift):
    more = (jitter + 1, drift) if jitter else (0, drift + 1)
    game = Game(*JOBS[name], *more)
    line, _ = game.play()
    assert line
    assert not right(name, game, line)
    assert right(name, game, [game.start])                      # a perfect sender is still read


@pytest.mark.parametrize("name,jitter", [("ethernet", 4), ("usb", 9), ("uart", 14)])
def test_random_lines_at_the_limit(name, jitter):
    game = Game(*JOBS[name], jitter)
    assert all(right(name, game, [game.start], rng=random.Random(i)) for i in range(20))


def test_without_half_mode_ethernet_is_lost():
    line, words, config, cell, grid = JOBS["ethernet"]
    assert Game(line, words, {**config, R.E_SSCFG: 0}, cell, grid, 1).play()[0]


def test_the_count_of_bits_can_be_forgotten():
    for jitter, stands in ((4, True), (5, False)):
        assert (Game(*JOBS["ethernet"], jitter, forget=False).play()[0] is None) == stands
