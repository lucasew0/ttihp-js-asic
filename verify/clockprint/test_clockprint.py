"""The chip hears who is speaking: the firmware of voices.py on the simulated chip."""

import canbus as B
import paper as P
import pytest
import study
import voices as V

IDS = (0x111, 0x222, 0x345)


def talk(make, seed, frames, swap=None, idle=None, **options):
    """Three nodes in turn; after `swap` frames the third one also speaks for the first."""
    rng = B.seeded(seed)
    own = B.crystal(rng)
    bus = make(rng, own, options)
    nodes = [B.Node(p, 0.3) for p in (40.0, -10.0, -30.0)]
    kinds = [B.message(rng, i) for i in IDS]
    for k in range(frames):
        j = k % 3
        who = nodes[2] if j == 0 and swap is not None and k >= swap else nodes[j]
        bus.send(kinds[j](), who, idle_bits=idle, seconds=0.003, rival=1 if rng.random() < 0.2 else None)
    return own, bus


def chip(rng, own, options):
    bus = B.Bus(rng, chip_ppm=own, chip_wander=0.3)
    V.setup(bus.board, **options)
    return bus


def paper(rng, own, options):
    return P.PaperBus(rng, chip_ppm=own, chip_wander=0.3, **options)


def test_a_voice_is_the_clock():
    own, bus = talk(chip, 1, 700, learn=200)
    heard = [r[2] * V.UNIT for r in V.table(bus.board).values()]
    assert heard == pytest.approx([own - 40, own + 10, own + 30], abs=9)


def test_an_impostor_is_heard_and_named():
    _, bus = talk(chip, 2, 1700, swap=1000)
    kinds = list(V.table(bus.board))
    found = V.alarms(bus.board)
    assert found and found[0][0] == kinds[0] and found[0][2] == kinds[2]


def test_an_honest_bus_is_quiet():
    _, bus = talk(chip, 2, 1700)
    assert V.alarms(bus.board) == []


@pytest.mark.parametrize("seed", [3, 4])
def test_paper_and_chip_agree(seed):
    """To the last clock, if the bus rests for twelve bits between frames (without that the chip skips an edge now and then)."""
    options = dict(limit=60, learn=2, long=2, fine=150)
    a, b = talk(chip, seed, 1500, swap=900, idle=12, **options)[1], talk(paper, seed, 1500, swap=900, idle=12, **options)[1]
    a.board.sim.clocks(3000)
    theirs = {k: (s["bits"], s["sum"] - V.MIDDLE, s["voice"] / 8 - V.MIDDLE, s["count"], s["last"] - V.MIDDLE, s["n"], s["before"])
              for k, s in b.table.items()}
    assert V.table(a.board) == theirs
    assert b.alarms and V.alarms(a.board)[0] == b.alarms[0]


def test_same_clock_is_not_heard():
    """A control: the alarm comes from the clock and from nothing else."""
    assert not study.play(2, 1200, 1500, same=True)["found"]
    assert study.play(2, 1200, 1500)["found"]
