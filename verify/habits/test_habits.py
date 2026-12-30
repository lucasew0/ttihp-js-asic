"""What does a program always do, and how close was it? (watch.py)"""

import json
import os
import random
import subprocess
import sys

import faults  # noqa: F401  (first: it starts the observer)
import desk
import late
import pytest
from braavos.byteasm import assemble
from habits import watch
from lib.board import Board
from made_up import Protocol
from partner_board import cores

HERE = os.path.dirname(os.path.abspath(__file__))


def chip(text):
    b = Board(cores.CHIP, cores.TOP, uio_in=0xFF, ena=1)
    b.write(0, assemble(text)[0])
    return b, watch.boards[-1][1]


def test_it_sees_every_instruction():
    b, eye = chip("""
        ldi  r1, 5
again:  st   r1, [r1+20]
        addi r1, r1, -1
        bne  again
        in   r2, 0x88
        halt""")
    b.write(0x8080, [0x500])
    b.clock(400)
    at, pairs = eye.habits()
    count = {i: v[0] for i, v in at.items()}
    assert count == {0: 1, 1: 5, 2: 5, 3: 5, 4: 1, 5: 1}
    n, taken, _, gap, word, lo, hi, ones, zeros, first, last = at[1]
    assert (lo, hi, ones, first, last) == (1, 5, 7, 21, 25) and word == assemble("st r1, [r1+20]")[0][0]
    assert at[3][1] == 4 and at[2][5:7] == [0, 4] and pairs == {7: [6, 7]}, "four jumps, then none"
    assert 10 < gap < 25


def test_it_says_what_is_new_in_the_order_of_time():
    text = """
        ldi  r3, 0
        ld   r1, [r3+30]
        cmpi r1, 7
        beq  seven
        st   r1, [r3+31]
        halt
seven:  st   r3, [r3+31]
        halt"""
    b, eye = chip(text)
    known = ({}, {})
    for v in (3, 4, 5, 3, 4, 5):
        b.write(30, [v])
        b.write(0x8080, [0x500])
        b.clock(200)
    watch.merge(known, eye.habits())
    eye.know(known)
    for v, want in ((4, []), (6, ["range"]), (7, ["range", "jump", "reached"])):
        b.write(30, [v])
        b.write(0x8080, [0x500])
        b.clock(200)
        got = [kind for _, _, kind, _, _ in eye.alarms() if kind != "late"]
        assert list(dict.fromkeys(got)) == want, (v, got)


def test_the_chip_notices_nothing(monkeypatch):
    """The same wires at the same moments, with the observer and without"""
    def play():
        d = desk.Desk(seed="same")
        d.plug_in()
        assert desk.visit(d, Protocol("adapter", 0), random.Random(1)) == [None] * 3
        return d.b.n, d.line[-200:], d.b.out
    with_it = play()
    assert isinstance(watch.boards[-1][1], watch.Library)
    monkeypatch.setattr(Board, "__init__", watch.init)
    n = len(watch.boards)
    assert play() == with_it and len(watch.boards) == n


@pytest.mark.parametrize("old", (True, False))
def test_right_runs_warn_before_one_is_wrong(old):
    """The USB adapter before its last repair: nothing left in runs that are still right. After it there are always 36 clocks"""
    _, wrong, least = late.spare("w96", 1, old)
    assert (wrong > 0 and least == 0) if old else (wrong == 0 and least >= 30), (wrong, least)


def test_the_list_leads_to_the_damaged_checksum():
    good, bad, _, alarms, names, _ = late.moments(True)
    first = [(late.name(names, a[1][1]), a[1][2]) for a in alarms if len(a) > 1]
    assert len(good) > 300 and 1 <= len(bad) < 15 and ("d2+4", "jump") in first, first


def test_any_bench(tmp_path):
    out = tmp_path / "habits.json"
    r = subprocess.run([sys.executable, os.path.join(HERE, "run.py"), str(out), os.path.join(HERE, "../nfc/rubbish.py"), "habits", "1", "2"], capture_output=True, text=True)
    (at, _), = json.load(open(out)).values()
    assert r.returncode == 0 and len(at) > 250, r.stdout + r.stderr[-500:]
