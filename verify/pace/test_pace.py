"""Pace: ticks from the edges of a lane. See race.py for how fast it goes."""

import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "../cores")]
import race  # noqa: E402
from race import PACED, R, score  # noqa: E402


@pytest.mark.parametrize("mhz", [0.05, 1, 6.5, 9])
def test_both_ways(mhz):
    n = 3 if mhz < 1 else 30
    assert score([(PACED, R.SS_PACE_BOTH)], mhz, frames=n, seed=2) == (n, n)


def test_receives_faster_than_with_wait():
    assert score([(PACED, R.SS_PACE_BOTH)], 28, frames=30, seed=2)[0] == 30
    assert score(race.WAYS["WAIT, one engine"], 28, frames=30, seed=2)[0] == 0


@pytest.mark.parametrize("wrong", [0, R.SS_PACE_RISE, R.SS_PACE_FALL])
def test_wrong_setting_is_seen(wrong):
    assert score([(PACED, wrong)], 6, frames=5) == (0, 0)


def test_core_by_someone_else(monkeypatch):
    """nandland's SPI_Master, with sigrok on the wires: the test of cores/ with the paced program."""
    import test_cores
    monkeypatch.setattr(test_cores, "SPI_TARGET", PACED.replace("wait low l2 resync", "wait low l0 resync"))
    make = test_cores.bench

    def bench(*a, **k):
        b = make(*a, **k)
        plain = b.setup_engine
        b.setup_engine = lambda *a, **k: plain(*a, **k, sscfg=R.SS_PACE_BOTH)
        return b
    monkeypatch.setattr(test_cores, "bench", bench)
    test_cores.test_spi_target()
