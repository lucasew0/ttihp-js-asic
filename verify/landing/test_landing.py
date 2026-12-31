"""A WAITEV that brings the word along and lands at the right place (landing.patch)"""

import os
import subprocess
import sys

import proofs
import pytest
import tumble
import two
from braavos.byteasm import AsmError, assemble
from braavos.spec import disassemble_byte
from design import CHIP, TOP
from landing import Landing
from lib.board import Board, R
from lib.prove import run_jobs
from model.byte_engine import EXECUTE, SLEEP
from prove.top import MEMORIES, load

HERE = os.path.dirname(os.path.abspath(__file__))


def test_proofs():
    load(proofs.OLD, MEMORIES), load(proofs.SRC, MEMORIES)
    assert run_jobs(proofs.jobs())


def test_random_programs():
    results = [tumble.trial(f"t99b/{i}") for i in range(4)]
    assert [x for x, _ in results] == [None] * 4 and sum(n for _, n in results) > 10


def test_control_the_old_model():
    from model.chip import Chip
    assert any(tumble.trial(f"t99b/{i}", model=type("Old", (Chip,), {"landed": ()}))[0] for i in range(4))


@pytest.mark.parametrize("i", range(4))
def test_two_devices_at_once(i):
    t = two.Two(f"t99b/{i}")
    old, new = max(t.speed("A first"), t.speed("B first")), t.speed("new")
    assert new > 1.35 * old, (str(t), old, new)
    assert "wrong" in t.run("no jump", 60)


@pytest.mark.parametrize("stop, kept", [(0x200, 2), (0x600, 2), (None, 0)])
def test_the_host_stops_it_while_it_waits(stop, kept):
    """Then both words that come afterwards are the host's. Control: not stopped, the program takes them"""
    for wait in ("waitev 1, r1", "waitev 1\nin r1, 0x0D"):
        b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        b.write(0, assemble(f"l: {wait}\nb l")[0])
        b.setup_engine(0, two.bits(two.HEARS.format(7)), 10, R.shift_cfg(tx_bits=8, rx_bits=8, autopull=False, autopush=True), 0, R.lane_cfg({}), 0, 0, 0, 0)
        b.write(R.glob(R.G_CTRL), 0x501)
        b.clock(300)
        if stop:
            b.write(R.glob(R.G_CTRL), stop)
        for v in (0x5A, 0xC3):
            for x in (0, *(v >> i & 1 for i in range(8)), 1, 1):
                b.sim.uio_in = 0xFE | x
                b.clock(20)
        b.clock(200)
        got = []
        while b.read(R.eng(0, R.E_STATUS)) & 0x20:
            got.append(b.read(R.eng(0, R.E_RXFIFO)))
        assert got == [0x5A, 0xC3][:kept], (wait, [hex(x) for x in got])


def test_by_hand():
    """Where it lands, what it takes, and how long it needs"""
    for mask, events, slot, port in ((0x25, 0x24, 1, 0x4D), (0x25, 0x20, 2, 0xB0), (0x25, 0x25, 0, 0x0D), (0xFF, 0x80, 7, 0xB8), (0x02, 0x03, 0, 0x2D)):
        m = Landing(phase=SLEEP, pc=10, ir=assemble(f"waitev {mask}, r3, jump")[0][0])
        m.step(1, 0, 0, 0, ~mask & 255)
        assert (m.phase, m.pc) == (SLEEP, 10)
        m.step(1, 0, 0, 0, events)
        assert (m.pc, m.addr, m.dest, m.req, m.we) == (10 + slot, 0x8000 | port, 3, 1, 0)
        n = 1
        while m.phase != EXECUTE:                                                       # the bus answers two clocks after it took the request
            m.step(1, 1, 1, 0x1234, 0)
            n += 1
        assert m.r[3] == 0x1234 and n <= 7


def test_assembler():
    for text, word in (("waitev 5", 0xB005), ("waitev 5, r2", 0xB405), ("waitev 5, jump", 0xB105), ("waitev 5, r7, jump", 0xBF05)):
        assert assemble(text)[0] == [word] and disassemble_byte(word) == text
    with pytest.raises((AsmError, KeyError, ValueError)):
        assemble("waitev 5, r1, r2")


def test_a_finished_program_made_shorter(tmp_path):
    out = tmp_path / "count"
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "landing.shorter", "crowd", "-k", "random_bus or gives_up"], cwd=os.path.join(HERE, ".."),
                       env=os.environ | dict(LANDING_COUNT=str(out), PYTHONPATH="."), capture_output=True, text=True)
    assert r.returncode == 0 and " passed" in r.stdout and int(out.read_text().split()[2]) >= 5, r.stdout[-1000:]
