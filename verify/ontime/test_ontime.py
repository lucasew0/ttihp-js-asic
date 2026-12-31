"""An engine that waits for a moment from its queue, and one that notes the moment of an edge (ontime.patch)"""

import os
import random
import subprocess
import sys

import echo
import proofs
import pytest
import tumble
from braavos.bitasm import AsmError, assemble
from braavos.spec import disassemble_bit
from design import CHIP, TOP
from lib.board import Board, R
from lib.prove import run_jobs
from ontime import OnTime, OnTimeChip
from prove import engine

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS = proofs.jobs()
PARTS = (lambda n: "writes" in n, lambda n: "decoder" in n or "WAIT" in n, lambda n: "raw" in n or "coder, " in n and "decoder" not in n)


@pytest.mark.parametrize("part", range(4))
def test_proofs(part):
    engine.load(proofs.OLD), engine.load(proofs.SRC)
    jobs = [j for j in JOBS if next((k for k, p in enumerate(PARTS) if p(j[0])), 3) == part]
    assert jobs and run_jobs(jobs)


def test_random_programs():
    results = [tumble.trial(f"to/{i}") for i in range(4)]
    assert [x[0] for x in results] == [None] * 4 and all(sum(x[k] for x in results) > 60 for k in (1, 2, 3))


class Early(OnTime):                                                # goes one clock too soon
    def op_wait(self, instr, lin, fifo, act):
        self.now, was = (self.now + (instr & 15 == 5)) & 0xFFFF, self.now
        super().op_wait(instr, lin, fifo, act)
        self.now = was


class Silent(OnTime):                                               # doesn't say that it was late
    def op_wait(self, instr, lin, fifo, act):
        error = self.s.error
        super().op_wait(instr, lin, fifo, act)
        if instr & 15 == 5:
            self.s.error = error


@pytest.mark.parametrize("wrong", (Early, Silent))
def test_control_wrong_models(wrong):
    class Wrong(OnTimeChip):
        kind = wrong
    assert any(tumble.trial(f"to/{i}", model=Wrong)[0] for i in range(4))


@pytest.mark.parametrize("i", range(3))
def test_an_echo_is_exact(i):
    r = random.Random(f"echo/{i}")
    delay, busy = r.randrange(300, 1500), r.choice((1, 3, 6))
    seen = echo.play("stamp", delay, [r.randrange(max(100, delay // 4 + 60), delay) for _ in range(40)], busy)
    assert len(seen["in"]) == 40 and echo.off(seen["in"], seen["a"]) == [0] and seen["a"] == seen["b"]


def test_today_it_is_not():
    r = random.Random(5)
    seen = echo.play("today", 600, [r.randrange(800, 1500) for _ in range(40)], 3)
    off = echo.off(seen["in"], seen["a"])
    assert off[-1] - off[0] > 20


def player(program="wait time side 0\nwait time side 1"):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.setup_engine(0, assemble(program), 1, 0, 0, R.lane_cfg({0: {"oe"}}), 0, 0, 0)
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    edges, now = [], [1]

    def look(s):
        if s.uo_out & 1 != now[0]:
            now[0] ^= 1
            edges.append(b.n)
    b.every_clock.append(look)
    return b, edges


TIMER, BASE = R.glob(R.TIMER), 40000               # so far on that a timer that nobody could set would take every moment for long gone


def test_four_edges_on_four_clocks():
    b, edges = player()
    b.write(TIMER, BASE)
    for t in (9000, 9001, 9002, 9004):
        b.write(R.eng(0, R.E_TXFIFO), BASE + t)
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(9000)
    assert [e - edges[0] for e in edges] == [0, 1, 2, 4] and not b.read(R.eng(0, R.E_FLAGS)) & 4


def test_too_late_is_at_once_and_is_noted():
    b, edges = player()
    b.write(TIMER, BASE)
    b.write(R.eng(0, R.E_TXFIFO), BASE + 1)                                # gone by when the engine starts
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(20)
    assert len(edges) == 1 and b.read(R.eng(0, R.E_FLAGS)) & 4


def test_the_host_stops_an_engine_that_waits():
    """The moment stays in the queue, and is kept if the engine is started again in time"""
    b, edges = player()
    b.write(TIMER, BASE)
    b.write(R.eng(0, R.E_TXFIFO), BASE + 9000)
    b.write(R.glob(R.G_CTRL), 0x01)
    b.clock(100)
    b.write(R.glob(R.G_CTRL), 0x10)
    b.clock(100)
    assert b.read(R.eng(0, R.E_STATUS)) >> 8 & 7 == 1
    b.write(R.glob(R.G_CTRL), 0x01)
    b.clock(9000)
    assert len(edges) == 1 and not b.read(R.eng(0, R.E_FLAGS)) & 4


def test_a_pulse_of_one_clock_and_a_full_queue():
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.setup_engine(0, assemble("wait rise l0 stamp\nwait fall l0 stamp"), 1, 0, 0, 0, R.lane_in(R.ui(0), R.ui(0)), R.lane_in(R.ui(0), R.ui(0)), 0)
    b.write(R.glob(R.G_CTRL), 1)
    for level, clocks in ((1, 1), (0, 2), (1, 7), (0, 5)):
        b.ui = level
        b.clock(clocks)
    assert not b.read(R.eng(0, R.E_FLAGS)) & 4
    b.ui = 1                                                        # a fifth edge has no room: it is lost, and that is noted
    b.clock(5)
    assert b.read(R.eng(0, R.E_FLAGS)) & 4
    t = [b.read(R.eng(0, R.E_RXFIFO)) for _ in range(4)]
    assert [x - t[0] & 0xFFFF for x in t] == [0, 1, 3, 10]


def test_words():
    for text, w in (("wait time", 0x2085), ("wait time side ~", 0x3885), ("wait time resync [2]", 0x22C5), ("wait rise l2 stamp", 0x20A6), ("wait fall l1 resync stamp", 0x2056)):
        assert assemble(text).words == [w] == assemble(disassemble_bit(w)).words, text
    with pytest.raises(AsmError):
        assemble("wait high l0 stamp")


def test_the_old_programs_have_the_old_words():
    code = "import sys; sys.path.insert(0, sys.argv[1])\nfrom braavos.bitasm import assemble\nprint([assemble(t).words for t in ('wait rise l1 resync [2]', 'wait low l3', 'wait !txavail', 'wait reflex')])"
    out = [subprocess.run([sys.executable, "-c", code, d], capture_output=True, text=True, check=True).stdout for d in (os.path.join(HERE, "../../sw"), os.path.join(os.environ["VERIFY_SRC"], "../sw"))]
    assert out[0] == out[1]
