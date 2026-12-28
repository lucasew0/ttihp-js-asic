"""Every pair of situations a bit-engine can be in (situations.py), each at least once, in a handful of short runs that a
solver wrote (runs.json, made by `python -m unseen`); and the proof that the pairs which never happen cannot happen."""

import json
import os

import pytest
from design import ENGINE, SRC

from unseen import hunt
from unseen.play import Player
from unseen.breaks import notices
from unseen.situations import NAMES, breakable, watched

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs.json")) as _f:
    RUNS = json.load(_f)


def test_every_pair():
    """The Verilog and the golden model do the same in all of them."""
    player = Player(ENGINE)
    for n, run in enumerate(RUNS):
        try:
            player.play(run)
        except AssertionError as e:
            pytest.fail(f"run {n}: {e}")


def test_nothing_left(tmp_path):
    """Pairs that no run shows are impossible, by induction from the reset on."""
    src = watched(SRC, str(tmp_path))
    files = [os.path.join(src, f) for f in ("braavos_bit_engine.v", "braavos_halfedge.v", "braavos_fifo.v")]
    player = Player(files, look=True)
    missing = hunt.unseen(hunt.together(v for run in RUNS for v in player.play(run)))
    assert len(missing) < 700                                       # a control: far fewer than the 21,632 pairs there are
    assert hunt.impossible(hunt.Engine(src), missing) == set(missing), "possible, but in no run"


@pytest.mark.parametrize("effect, noticed", [(0, False), (1, True), (2, True), (4, True)])
def test_a_break_in_one_pair(tmp_path, effect, noticed):
    """A control: an engine that goes wrong only while a stuffed Manchester bit is held and the queue is full."""
    src = breakable(SRC, str(tmp_path))
    files = [os.path.join(src, f) for f in ("braavos_bit_engine.v", "braavos_halfedge.v", "braavos_fifo.v")]
    assert notices(files, RUNS, (NAMES.index("tx queue full"), NAMES.index("held bit is stuffed")), effect) == noticed
