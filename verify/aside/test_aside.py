"""A second byte-engine that can't disturb the first one (second-engine.patch)"""

import os
import random
import subprocess
import sys

import apart
import beside
import chaos
import pytest
import split
from braavos.byteasm import assemble
from design import CHIP, TOP
from lib.board import Board
from lib.prove import run_jobs
from model.chip import Chip

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ["VERIFY_SRC"]


def test_no_trace_of_the_second_one():
    jobs = [(f"with engine {e}", apart.apart, (SRC, e)) for e in range(4)]
    jobs += [(f"control: without '{c}'", apart.controls, (SRC, 3, c)) for c in apart.RULES]
    jobs += [("control: the second one first", apart.second_wins, (SRC,)), ("nobody starts it", apart.same, (SRC, os.path.join(HERE, "../../src")))]
    apart.load(SRC, apart.MEMORIES)
    assert run_jobs(jobs)


@pytest.mark.parametrize("i, job", enumerate(beside.JOBS))
def test_a_second_protocol_beside_a_finished_program(i, job):
    p, n, wrong = beside.trial(job, "t97", i)
    assert wrong is None and n > 2


def test_control_a_chip_in_which_the_second_one_goes_first(tmp_path):
    for f in os.listdir(SRC):
        text = open(os.path.join(SRC, f)).read()
        if f == "project.v":
            text = text.replace("se_gnt = se_req & ~h_req & ~be_req", "se_gnt = se_req & ~h_req").replace("be_gnt = be_req & ~h_req;", "be_gnt = be_req & ~h_req & ~se_req;")
        (tmp_path / "src").mkdir(exist_ok=True)
        (tmp_path / "src" / f).write_text(text)
    for d in ("sw", "test"):
        os.symlink(os.path.join(os.path.dirname(SRC), d), tmp_path / d)
    r = subprocess.run([sys.executable, os.path.join(HERE, "beside.py"), "t97", "0", "1", "i2c", "mouse"], env=os.environ | {"VERIFY_SRC": str(tmp_path / "src")}, capture_output=True, text=True)
    assert r.stdout.count("the wires differ") == 2, r.stdout + r.stderr[-1000:]


def test_the_usb_adapter_in_two_halves():
    old = split.adapter.PROGRAM
    try:
        split.use(split.halves())
        d = split.desk.Desk(seed="t97")
        d.plug_in()
        for i in (0, 1, 7, 9):
            assert split.desk.visit(d, split.desk.Protocol("t97", i), random.Random(i)) == [None] * 3
        p, n, deaf, wrong = split.short("t97", 1, step=6000)
        assert n > 90 and (deaf, wrong) == (0, [])
        split.use(old)
        assert split.short("t97", 1, step=6000)[2] > 5, "control: one byte-engine does both"
    finally:
        split.use(old)


@pytest.mark.parametrize("i", range(2))
def test_random_memories_on_both(i):
    assert chaos.trial(f"t97/{i}")[0] is None


def test_control_the_model_without_it():
    assert chaos.trial("t97/0", model=Chip)[0]


def test_start_and_stop_at_any_moment():
    """Also on the very clock on which it halts, where the first byte-engine has a known fault (order/)"""
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1, half=4)
    b.write(0x100, assemble("start: ld r1, [r2+10]\naddi r1, r1, 1\nst r1, [r2+10]\nhalt", origin=0x100)[0])
    want = 0
    for wait in range(60):
        b.write(10, [0])
        b.write(split.SECOND, [0x8100])
        b.clock(wait)
        b.write(split.SECOND, [0])
        b.clock(20)
        before = b.sim.snapshot()
        assert not b.read(split.SECOND) >> 15
        for again in (0x8100, 0x8100):
            b.write(split.SECOND, [again])
        b.clock(60)
        assert not b.read(split.SECOND) >> 15 and b.read(10) in (1, 2, 3), wait
        want += b.read(10) > 1
        b.sim.restore(before)
    assert want
