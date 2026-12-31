"""One engine gets another program while the others go on, and nobody can tell what was there before."""

import os
import subprocess
import sys

import pytest

import washing.proofs as proofs
from lib.board import Board, run
from lib.prove import run_jobs
from washing import swap, wash

HERE = os.path.dirname(os.path.abspath(__file__))


def test_as_good_as_new_from_every_state():
    """and without any single step of the washing it isn't"""
    assert run_jobs(proofs.jobs(), quiet=True)


@pytest.mark.parametrize("seed", range(1000, 1008))
def test_exchange_while_the_others_go_on(seed):
    near, new, reads, edges, _ = swap.one(seed)
    assert (near, new, reads) == (0, 0, True) and edges > 0


def test_control_only_stopped():
    r = [swap.one(seed, washed=False) for seed in range(1000, 1004)]
    assert all(near == 0 for near, *_ in r) and sum(new > 0 or not reads for _, new, reads, *_ in r) >= 3


def test_control_the_wrong_engine(monkeypatch):
    """The comparison of the neighbours sees it when one of them is touched"""
    right = wash.wash
    monkeypatch.setattr(wash, "wash", lambda host, e: right(host, 2))
    assert any(swap.one(seed)[0] for seed in range(1000, 1004))


def test_how_long_it_takes():
    b = Board(swap.CHIP, swap.TOP, uio_in=0xFF, ena=1)
    n = b.n
    run(wash.wash(b.host, 0))
    assert b.n - n < 12100                      # 200 us with a host clock of 6 MHz
    assert wash.CLOCKS < 4 * 8 * 5              # the program is over before the next write can have arrived


def after_another(how):
    env = {**os.environ, "EARLIER": "random", "WASH": how, "PYTHONPATH": "."}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "washing.earlier", "kind", "-k", "i2c"], cwd=os.path.join(HERE, ".."), env=env,
                       capture_output=True, text=True)
    assert "chips with an earlier life" in r.stdout, r.stdout[-2000:]
    return r.returncode


def test_i2c_after_another_program():
    assert after_another("1") == 0 and after_another("0") == 1
