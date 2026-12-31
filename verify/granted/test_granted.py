"""What our proofs take for granted: shown, or looked at in real runs"""

import ctypes
import os
import random
import subprocess
import sys

import along
import isolate.__main__ as isolate
import plug
import pytest
import world
import z3
from braavos.byteasm import assemble
from design import CHIP, TOP
from habits.watch import find, state
from lib import board as lib_board
from lib import cost
from lib.board import Board, R
from lib.prove import run_jobs
from made_up import Protocol
from model.byte_engine import ByteEngine

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(CHIP[0])
KINDS = ["nop", "add r1, r2", "addi r1, r1, 1", "ldi r1, 5", "lui r1, 5", "ld r1, [r0+20]", "st r1, [r0+20]", "in r1, 0xB8", "out r1, 0xB1", "b on\non:", "beq on\non:", "jal r7, on\non:",
         "waitev 0x10", "cmpi r1, 3", "andi r1, 3", "shri r1, 2"]


def on_the_chip(text):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    at, _, _, _ = find(b.sim, lambda: Board(CHIP, TOP, uio_in=0xFF, ena=1))
    phase, when = ctypes.c_uint8.from_address(state(b.sim) + at), []
    b.write(0, assemble(f"nop\n{text}\nnop\nhalt")[0])
    b.every_clock.append(lambda s: when.append(b.n) if phase.value == along.EXECUTE else None)
    b.write(R.glob(R.G_CTRL), 0x500)
    b.clock(60)
    return when[2] - when[1]


def in_the_model(text):
    code, m, when, back = assemble(f"nop\n{text}\nnop\nhalt")[0], ByteEngine(), [], [None, None]
    for n in range(60):
        if m.phase == along.EXECUTE:
            when.append(n)
        ask = (m.addr & 511 if m.addr < 0x4000 else None) if m.req and not m.we else -1
        data = back.pop(0)
        m.step(1, 1, data is not None, data or 0, 0x10)
        back.append(None if ask == -1 else code[ask] if ask is not None and ask < len(code) else 0)
    return when[2] - when[1]


@pytest.mark.parametrize("text", KINDS)
def test_the_clocks_of_every_instruction(text):
    """Nobody had ever measured them for our time calculations, which were wrong up to idea 98"""
    word = assemble(f"nop\n{text}\nnop\nhalt")[0][1]
    assert cost.clocks(word) == on_the_chip(text) == in_the_model(text)


def test_the_clocks_that_the_host_takes():
    """One at most for each of its words, which are 64 clocks apart: counted on every clock for a host that begins at any moment"""
    for n in range(1, 700):
        most = max(sum((t + first) % 64 == 0 for t in range(n + 20)) for first in range(64))         # (never more than 20 here)
        assert cost.beside_host(n) - n <= most <= 12
        need = n + cost.beside_host(n) - n
        assert (need - 1) // 64 + 1 == cost.beside_host(n) - n


def test_all_sixteen_kinds():
    assert {assemble(f"nop\n{t}\nnop\nhalt")[0][1] >> 12 for t in KINDS} >= set(range(16)) - {10}          # (jr: a jump like jal)


def test_the_chips_own_registers():
    assert run_jobs(world.jobs(SRC))


def test_nothing_disturbs_an_engine_the_pads_may_differ():
    isolate.load(SRC, isolate.MEMORIES)
    assert run_jobs([(f"engine {e}", isolate.isolated, (SRC, e)) for e in range(4)] + [(f"control: {c}", isolate.controls, (SRC, 0, c)) for c in isolate.CHANNELS])


@pytest.fixture
def watched(monkeypatch):
    monkeypatch.setattr(along, "found", {})
    monkeypatch.setattr(along, "unknown", along.Counter())
    monkeypatch.setattr(lib_board.Board, "__init__", along.init_)
    monkeypatch.setattr(along, "offered", [along.Program(*x) for x in along.programs("lesson")])
    return lambda: {rule: (n, bad) for rules in along.found.values() for rule, (n, bad, _) in rules.items()}


def visit(i=0):
    b = plug.Socket()
    assert plug.visit(b, Protocol("t98", i, (100, 1000)), random.Random(i)) == [None] * 3
    return b


def test_a_program_in_its_bench(watched):
    visit()
    seen = watched()
    assert not any(bad for _, bad in seen.values()), seen
    assert seen["at top"][0] > 100 and seen["what a port can hand over"][0] > 100 and seen["no slower than the proof says"][0] > 100


def test_control_the_old_clocks(watched, monkeypatch, tmp_path):
    monkeypatch.setattr(along.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(sys.modules["walk"], "cost", lambda w: 6 if w >> 12 in (4, 6) else 4)
    visit()
    assert watched()["no slower than the proof says"][1] >= 5


def test_control_a_rule_that_is_not_true(watched):
    along.offered[0].rules.reads[R.E_STATUS] = lambda v: v & 0x20 == 0             # "there is never a word"
    visit()
    assert {r for r, (_, bad) in watched().items() if bad} == {"what a port can hand over"}


def test_control_somebody_writes_the_memory(watched):
    b = visit()
    names = b.names
    b.write(names["COUNT"], [7])
    b.clock(2000)
    assert watched()["nobody else writes the words that the rules speak of"][1]
    b.write(names["top"], [0xF000])
    b.clock(2000)
    assert watched()["nobody else changes the program"][1]


def test_as_a_plugin():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "granted.along", "span/test_span.py::test_length_and_cut[0]"], cwd=os.path.join(HERE, ".."),
                       env=os.environ | dict(GRANTED="span", PYTHONPATH="."), capture_output=True, text=True)
    assert r.returncode == 0 and "span: at main: " in r.stdout and "BROKEN" not in r.stdout, r.stdout[-2000:]


def test_free_choice_in_a_rule():
    x = z3.BitVec("which", 16)
    assert along.true(x == 5) and not along.true(z3.And(x == 5, x == 6))
