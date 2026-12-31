"""An OUT that notices by itself that this sender has lost, and leaves the line alone from then on (yielding.patch)"""

import os
import subprocess
import sys

import proofs
import pytest
import race
import tumble
from braavos.bitasm import assemble
from braavos.spec import disassemble_bit
from design import CHIP, TOP
from lib.board import Board, R
from lib.prove import Counterexample, run_jobs
from prove import engine
from yielding import Yielding, YieldingChip

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS = proofs.jobs()


@pytest.mark.parametrize("part", range(2))
def test_proofs(part):
    engine.load(proofs.OLD), engine.load(proofs.SRC)
    assert run_jobs([j for j in JOBS if ("writes" in j[0]) == bool(part)])


def test_control_the_chip_that_we_have_is_not_silent(monkeypatch):
    monkeypatch.setattr(proofs, "SRC", proofs.OLD)
    with pytest.raises(Counterexample):
        proofs.silent()


def test_random_programs():
    results = [tumble.trial(f"ty/{i}") for i in (1, 2, 4, 7)]
    assert [x for x, _, _ in results] == [None] * 4 and sum(n for _, n, _ in results) > 200 and sum(n for _, _, n in results) > 100


class Forgets(Yielding):                                                 # lets go one bit too late
    def raw_level(self, instr, lane, b, wire):
        before = self.s.collision
        super().raw_level(instr, lane, b, wire)
        return b | (instr >> 1 & before)


class Stale(Yielding):                                                  # looks although there was no bit before
    def raw_level(self, instr, lane, b, wire):
        self.s.tx_seen, was = 1, self.s.tx_seen
        level = super().raw_level(instr, lane, b, wire)
        self.s.tx_seen = was
        return level


@pytest.mark.parametrize("kind", (Forgets, Stale))
def test_control_wrong_models(kind):
    class Wrong(YieldingChip):
        def reset(self):
            super().reset()
            for e in self.engines:
                e.__class__ = kind
    assert any(tumble.trial(f"ty/{i}", model=Wrong)[0] for i in (4, 0, 3, 1))


@pytest.mark.parametrize("i", range(4))
def test_races(i):
    """Shortest bit: 5 clocks, 6 with a clock of cable; a clock less with `yield`, two less with `look yield`"""
    t = race.Race(f"test/{i}")
    old, by_in, look = (t.lengths(k) for k in ("old", "in", "look"))
    assert (min(old), min(by_in), min(look)) == (5 + t.delay, 4 + t.delay, 3 + t.delay), (str(t), old, by_in, look)
    assert by_in == list(range(4 + t.delay, 13)) and look == list(range(3 + t.delay, 13))


@pytest.mark.parametrize("i", range(2))
def test_another_sender_is_early(i):
    """By two clocks: then `look` comes too late at every length, and an `in` in the middle of the bit is right"""
    t = race.Race(f"test/{i}")
    assert t.lengths("in", 2) == [10, 11, 12] and t.lengths("look", 2) == []


@pytest.mark.parametrize("kind", ("no look", "no yield", "look at all"))
def test_control_each_word_is_needed(kind):
    assert all(race.Race(f"test/{i}").run(kind, 8) for i in range(2))


@pytest.mark.parametrize("clear", (False, True))
def test_a_lost_race_is_remembered(clear):
    """The host stops an engine that has lost and starts it again: it stays silent until the flag is cleared. So a program begins with `clr coll`, or the host clears it"""
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.setup_engine(0, assemble("set l0=1\npull block\nwait low l0 resync\nout l0 tsr look yield [7]\nout l0 tsr look yield [7]\ne: out l0 tsr yield [7]\njmp e"), 1,
                   R.shift_cfg(tx_bits=0, rx_bits=0, autopull=False, autopush=False), 0, R.lane_cfg({0: {"od"}}), 0, 0, 0, 0)
    b.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(0, 0))
    b.write(R.eng(0, R.E_TXFIFO), 0b01)
    b.write(R.glob(R.G_CTRL), 0x01)
    lows = []
    b.every_clock.append(lambda s: lows.append(s.uio_oe & ~s.uio_out & 1))
    b.sim.uio_in = 0xFE                                                  # somebody else holds the line
    b.clock(300)
    assert not any(lows) and b.read(R.eng(0, R.E_FLAGS)) & 2
    b.write(R.glob(R.G_CTRL), 0x200)
    if clear:
        b.write(R.eng(0, R.E_FLAGS), 2)
    b.write(R.eng(0, R.E_TXFIFO), 0b1000)
    b.write(R.glob(R.G_CTRL), 0x01)
    b.sim.uio_in = 0xFF
    b.clock(20)
    b.sim.uio_in = 0xFE
    b.clock(5)
    b.sim.uio_in = 0xFF
    b.clock(300)
    assert any(lows) == clear


def test_words():
    for text, w in (("out l0 tsr", 0x4000), ("out l0 tsr look", 0x4004), ("out l0 tsr yield", 0x4002), ("out l2 tsr crc look yield [3]", 0x438E)):
        assert assemble(text).words == [w] == assemble(disassemble_bit(w)).words


def test_the_old_programs_have_the_old_words():
    code = "import sys, glob; sys.path.insert(0, sys.argv[1])\nfrom braavos.bitasm import assemble\nprint([assemble(t).words for t in ('out l1 tsr crc [2]', 'out l3 reflex', 'out l0 0')])"
    trees = (os.path.join(HERE, "../../sw"), os.path.join(os.environ["VERIFY_SRC"], "../sw"))
    a, b = (subprocess.run([sys.executable, "-c", code, t], capture_output=True, text=True, check=True).stdout for t in trees)
    assert a == b != ""
