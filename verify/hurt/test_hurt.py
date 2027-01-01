"""The questions, put to simulated chips: a whole one whose host keeps its own time, and some with one broken part. And programs on other engines."""

import os
import random
import shutil
import subprocess
import sys

import pytest

import ask
import move
import parts
from design import CHIP
from test_silicon import Real  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ALL = set(parts.PARTS)
# (in project.v unless it says otherwise, what is under suspicion)
BREAKS = {
    "engine 2 hears one of its four lanes badly": (".lane_in(e_lin[ge])", ".lane_in(e_lin[ge] & {4{1'b1}} & ~((ge == 2) ? 4'd4 : 4'd0))", {"E2"}),
    "pin 5 stays low": ("assign p_out[gp] = en &", "assign p_out[gp] = (gp != 5) & en &", {"P5"}),
    "pin 11 listens to another engine": ("wire [1:0] pe = pinsel[gp][3:2];", "wire [1:0] pe = pinsel[gp][3:2] & ((gp == 11) ? 2'd2 : 2'd3);", {"P11"}),
    "input 18 hangs": ("{11'd0, ui_s2[4:0],", "{11'd0, ui_s2[4:3], 1'b0, ui_s2[1:0],", {"P18"}),
    "the byte-engine can't subtract": ("alu = {1'b0, vd} - {1'b0, vs}", "alu = {1'b0, vd} + {1'b0, vs}", {"B"}),
    "the chip gives a wrong name": ("16'hC401", "16'hC400", ALL),
}


@pytest.fixture(scope="module")
def questions():
    return list(ask.questions(1))


def verdict(chip, checks):
    return ask.ask(checks, chip.reset, chip.pins, chip.wait, chip.spi_bytes)


def test_a_whole_chip(questions):
    """Whatever the host's clock and pauses"""
    assert verdict(Real("whole"), questions) == (ALL, set())


@pytest.mark.parametrize("name", list(BREAKS))
def test_a_broken_part_is_named(questions, tmp_path, name):
    old, new, suspects = BREAKS[name]
    files, hits = [shutil.copy(f, tmp_path) for f in CHIP], 0
    for f in files:
        text = open(f).read()
        hits += text.count(old)
        open(f, "w").write(text.replace(old, new))
    assert hits == 1
    left, out = verdict(Real(name, files), questions)
    assert suspects <= out and len(out) <= len(suspects) + 1 and left == ALL - out              # one round of questions may leave a pin in doubt


def test_every_program_comes_to_rest(questions):
    """The answers would otherwise depend on when the host asks: they are the same if it takes its time."""
    class Late(Real):
        def wait(self, n):
            super().wait(n + 3000 * (n > 50))
    r = random.Random(1)
    assert verdict(Late("late"), r.sample(questions, 25)) == (ALL, set())


def test_the_queue_gets_full():
    """What `words` is for. An engine that runs takes the words out faster than SPI brings them."""
    from world import Board
    seen = []

    class Look(parts.Parts):
        def ask(self, needs, addr, n=1):
            got = super().ask(needs, addr, n)
            if addr & 0x801F == 0x8000 | parts.R.E_TXFIFO:
                seen.append((addr >> 5 & 3, got[0]))
            return got
    t = Look(Board(), lambda *_: None)
    checks = [(n, a) for n, (name, a) in enumerate(parts.plan()) if name == "words"]
    for n, a in checks:
        t.words(random.Random(f"hurt {n}"), *a)
    assert len(checks) == 16 and seen == [(e, level) for _ in range(4) for e in range(4) for _ in "ab" for level in range(5)]


def test_the_verdict():
    good = lambda *wrong: parts.good([w.split() for w in wrong])[1]                          # noqa: E731
    assert good() == set()
    assert good("E1 P3", "E1 P4 C0") == {"E1"}
    assert good("E1 P3") == {"E1", "P3"}
    assert good("E1 P3", "E2 P4") == {"E1", "E2", "P3", "P4"}
    assert good("E1", "") == ALL


def test_moved():
    place = [2, 3, 1, 0]
    send = lambda a, *w: bytes([2, a >> 8, a & 255]) + b"".join(x.to_bytes(2, "big") for x in w)          # noqa: E731
    assert move.moved(send(0x4020, 7), place) == send(0x4060, 7)
    assert move.moved(send(0x8045, 7), place) == send(0x8025, 7)
    assert move.moved(send(0x8080, 0x121), place) == send(0x8080, 0x100 | 1 << 2 | 1 << 7)
    assert move.moved(send(0x8083, 0x10 | 3 << 2 | 1), place) == send(0x8083, 0x10 | 0 << 2 | 1)
    assert move.moved(send(0, 0x6000 | 0x2C, 0xB001, 0x60B0), place) == send(0, 0x6000 | 0x2C | 0x40, 0xB004, 0x60B0)
    assert move.moved(bytes([3, 0x80, 0x0B, 0, 0, 0]), place) == bytes([3, 0x80, 0x4B, 0, 0, 0])


@pytest.mark.parametrize("place", ["0123", "3012"])
def test_a_real_program_on_other_engines(place):
    env = {**os.environ, "PLACE": place, "PYTHONPATH": os.path.join(HERE, "..")}
    test = "heldout/test_heldout.py::test_heldout[tlc5620]"
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "hurt.move", test], cwd=os.path.join(HERE, ".."), env=env, capture_output=True, text=True)
    assert "1 passed" in r.stdout or "1 skipped" in r.stdout, r.stdout[-2000:]
