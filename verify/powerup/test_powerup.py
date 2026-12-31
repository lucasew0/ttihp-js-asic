"""A memory that holds random bits when the power comes on, and the watcher that names every use of a word that nobody has written"""

import json
import os
import subprocess
import sys

import pytest
from lib import sim
from lib.board import Board, R
from braavos.bitasm import assemble as bits
from braavos.byteasm import assemble
from design import CHIP, TOP
from powerup import ends, watch

VERIFY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


@pytest.fixture
def seen(monkeypatch):
    monkeypatch.setattr(sim, "build", watch.build_)
    watch.take("before")                                                        # (what an earlier test has left)
    monkeypatch.setattr(watch, "found", type(watch.found)(set))

    def take():
        watch.take("here")
        return sorted(watch.found)
    return take


def chip(monkeypatch, seed):
    monkeypatch.setenv("POWERUP", str(seed)) if seed else monkeypatch.delenv("POWERUP", raising=False)
    return Board(CHIP, TOP, uio_in=0xFF, ena=1)


def test_random_bits(monkeypatch):
    whole = [chip(monkeypatch, seed).read(0, 512) for seed in (None, 1, 1, 2)]
    assert whole[0] == [0] * 512 and whole[1] == whole[2] != whole[3]
    for w in whole[1:]:
        assert len(set(w)) > 480 and 0.45 < sum(bin(x).count("1") for x in w) / 8192 < 0.55


COUNTS = "{}l: in r1, 0xB0\nld r2, [r0+30]\nadd r2, r1\nst r2, [r0+30]\nout r2, 0xB0\nw: waitev 0x20\nb l"


def adds(b, first):
    b.write(0, assemble(COUNTS.format(first))[0])
    b.write(R.glob(R.MBOX), 5)
    b.write(R.glob(R.G_CTRL), 0x500)
    b.clock(200)
    b.write(R.glob(R.MBOX), 7)
    b.clock(200)
    return [b.read(R.glob(R.MBOX)) for _ in range(2)]


def test_a_forgotten_variable(monkeypatch, seen):
    """A sum that nobody sets to 0. With a memory of zeros everything is right, and only the watcher notices"""
    assert adds(chip(monkeypatch, None), "") == [5, 12] and seen() == [(1, 30, 1)]
    assert adds(chip(monkeypatch, 1), "") != [5, 12]


def test_the_right_program(monkeypatch, seen):
    assert [adds(chip(monkeypatch, s), "st r0, [r0+30]\n") for s in (None, 1, 2)] == [[5, 12]] * 3 and seen() == []


@pytest.mark.parametrize("text, want", (("b 9", (0, 9, 9)), ("in r3, 0x2D\nhalt", (4, 0x2D, 0)), ("in r3, 0xB0\nhalt", (4, 0xB0, 0))))
def test_each_kind_is_named(monkeypatch, seen, text, want):
    b = chip(monkeypatch, 1)
    b.write(0, assemble(text)[0])
    b.write(R.glob(R.G_CTRL), 0x500)
    b.clock(60)
    assert want in seen()


def test_a_bit_engine_runs_over_the_end(monkeypatch, seen):
    for wrap, want in ((".wrap_target\nset l0=1\nset l0=0\n.wrap", []), ("set l0=1\njmp 9", [(3, 1, 9)])):
        b = chip(monkeypatch, 1)
        b.setup_engine(1, bits(wrap), 4, 0, 0, 0, 0, 0, 0, 0)
        b.write(R.glob(R.G_CTRL), 2)
        b.clock(100)
        assert [x for x in seen() if x[0] == 3][:1] == want


def test_the_host_too(monkeypatch, seen):
    b = chip(monkeypatch, 1)
    b.write(300, 1)
    b.read(300)
    assert (2, 300, 0) not in seen() and (2, 301, 0) in seen()                  # (the port fetches the next word ahead)


@pytest.mark.parametrize("seed", (1, 2))
def test_the_usb_adapter_starts_nothing_empty(monkeypatch, seen, seed):
    """Idea 95 started all four bit-engines, one of them without a program: until a driver came it carried out random bits"""
    monkeypatch.setenv("POWERUP", str(seed))
    import adapter
    from desk import Desk
    Desk(adapter.PROGRAM, "powerup").plug_in()
    assert [x for x in seen() if x[0] in (0, 1, 3)] == []


@pytest.mark.parametrize("missing, bad", ((18, True), (99, False)))
def test_a_forgotten_store_that_no_other_test_misses(tmp_path, missing, bad):
    """Idea 74, one chip teaches another. Without its 19th `st` an engine carries out a word that nobody has written, and the tests of 74 still pass"""
    env = {**os.environ, "FORGET": str(missing), "UNWRITTEN": str(tmp_path / "list"), "PYTHONPATH": ".", "POWERUP": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "powerup.watch", "-p", "powerup.forget", "pass", "-k", "speaks and 12"], cwd=VERIFY, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
    assert [3, 1, 0] in [x[:3] for x in json.load(open(tmp_path / "list"))] if bad else not [x for x in json.load(open(tmp_path / "list")) if x[0] in (0, 1, 3)]


def test_no_program_goes_behind_its_end():
    """Idea 91 did: `jmp d` with nothing behind `d:`"""
    p = [(f, line, ends.loose(p)) for f in ends.files() for line, p in ends.texts(open(os.path.join(ends.ROOT, f)).read())]
    assert len(p) > 150 and not [x for x in p if x[2]]
    assert ends.loose(bits(".wrap_target\njmp pin l0 a\nset l1=0\njmp d\na: set l1=1\nnop\nd:\n.wrap")) and ends.loose(bits("set l0=1\nset l0=0\n.wrap_target\nnop\n.wrap\nset l0=1"))
