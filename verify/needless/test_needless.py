"""Does every instruction of a program do something? (flow.py)"""

import os
import random
import subprocess
import sys

import against_model
import flow
import plant
import pytest
from lib import board  # noqa: F401  (sets the paths)
from braavos.byteasm import assemble

HERE = os.path.dirname(os.path.abspath(__file__))


def finds(text, origin=0):
    words, lines = assemble(text, origin)[0], flow.places(text, origin)[1]
    return [(text.splitlines()[lines[a]].strip(), what) for a, what in flow.of_text(text, words, origin).finds()]


GOOD = """
        b    main
table:  .word 7
main:   in   r1, 0x0D
        ldi  r2, 0
loop:   mov  r3, r1
        shri r1, 1
        andi r3, 1
        beq  even
        addi r2, r2, 1
even:   cmpi r1, 0
        bne  loop
        call tell
        b    main
tell:   out  r2, 0x0C
        ret
"""


def test_nothing_to_say():
    assert finds(GOOD) == [] and finds("        nop\n" * 300 + GOOD) == []


@pytest.mark.parametrize("right, wrong, traces", [
    ("call tell", "nop", {"no use": ["ldi  r2, 0", "addi r2, r2, 1"], "never run": ["tell:   out  r2, 0x0C", "ret"]}),
    ("ldi  r2, 0", "ldi  r1, 0", {"has it already": ["loop:   mov  r3, r1", "shri r1, 1"], "always goes": ["beq  even"], "never run": ["addi r2, r2, 1"], "never goes": ["bne  loop"]}),
    ("cmpi r1, 0", "cmpi r3, 9", {"no use": ["ldi  r2, 0", "addi r2, r2, 1"], "always goes": ["bne  loop"], "never run": ["call tell", "b    main", "tell:   out  r2, 0x0C", "ret"]}),
    ("        ret", "        nop", {"runs out of the program": ["nop"], "never run": ["b    main"], "has it already": ["ldi  r2, 0"]}),
    ("        b    main\ntable:", "        nop\ntable:", {"runs into a table": ["nop"], "never run": "all"}),
    ("bne  loop", "beq  loop", {}),                                                     # wrong, and yet everything has a use: not every mistake leaves a trace
])
def test_the_traces_of_a_mistake(right, wrong, traces):
    assert GOOD.count(right) == 1
    got = {}
    for line, what in finds(GOOD.replace(right, wrong)):
        got.setdefault(what, []).append(line)
    if traces.get("never run") == "all":
        assert len(got.pop("never run")) == 13 and got == {k: v for k, v in traces.items() if v != "all"}
    else:
        assert got == traces


def test_jumps_that_nobody_can_follow():
    """An address out of the memory: then the program may go on at any label and behind any call, and nothing there may be called useless"""
    text = "        ld   r6, [r0+9]\n        jr   r6\none:    out  r1, 0x0C\n        halt\ntwo:    ldi  r1, 5\n        halt\n"
    assert finds(text) == [("two:    ldi  r1, 5", "no use")]
    assert finds(text.replace("jr   r6", "jr   r7")) == [("ld   r6, [r0+9]", "no use")] + [(x, "never run") for x in ("one:    out  r1, 0x0C", "halt", "two:    ldi  r1, 5", "halt")]


def test_started_again_behind_a_halt():
    """A start without a reset goes on behind the HALT with the registers as they were: the 5 has a use. So says the check, and so does the chip"""
    text = "        ldi  r1, 5\n        ldi  r2, 1\n        st   r2, [r0+20]\n        halt\n        st   r1, [r0+21]\n        halt\n"
    assert finds(text) == []
    from design import CHIP, TOP
    for words, want in ((assemble(text)[0], 5), ([0xF000, *assemble(text)[0][1:]], 0)):
        b = board.Board(CHIP, TOP, uio_in=0xFF, ena=1)
        b.write(0, words)
        b.write(20, [0, 0])
        for _ in range(2):
            b.write(board.R.glob(board.R.G_CTRL), 0x100)
            b.clock(200)
        assert b.read(20, 2) == [1, want]


@pytest.mark.parametrize("part", range(4))
def test_against_the_model(part):
    """Random programs on the golden model: every value is one that the analysis allows, and without the useless instructions the outside sees the same"""
    for i in range(300 * part, 300 * part + 300):
        words = against_model.drawn(random.Random(f"t100/{i}"))
        against_model.check(words, 0, f"t100/{i}", range(len(words)))


@pytest.mark.parametrize("wrong", ["a use forgotten", "a carry forgotten", "a way forgotten", "a halt is the end"])
def test_control_a_wrong_analysis(wrong, monkeypatch):
    right, step = flow.reads_writes, flow.Flow.step
    if wrong == "a use forgotten":
        monkeypatch.setattr(flow, "reads_writes", lambda w: (right(w)[0] - ({w >> 9 & 7} if w >> 12 == 7 else set()), right(w)[1]))
    elif wrong == "a carry forgotten":
        monkeypatch.setattr(flow, "low", lambda a, b, c, low=flow.low: flow.Bits(low(a, b, c).ones, low(a, b, c).may & 0x7FFF))
    elif wrong == "a halt is the end":
        monkeypatch.setattr(flow.Flow, "step", lambda s, a, *x: [] if s.word(a) == 0xF001 else step(s, a, *x))
    else:
        monkeypatch.setattr(flow.Flow, "step", lambda s, a, *x: step(s, a, *x)[:1])
    with pytest.raises(AssertionError):
        for i in range(400):
            words = against_model.drawn(random.Random(f"t100/{i}"))
            against_model.check(words, 0, f"t100/{i}", range(len(words)))


def test_planted_mistakes():
    """One mistake at a time in the small program: a good part leaves a trace, without any test of the program"""
    words, about = assemble(GOOD)[0], flow.tables(GOOD)
    r, right = random.Random(100), plant.signs(words, 0, about)[0]
    code = sorted(plant.signs(words, 0, about)[1].before)
    n = sum(bool(plant.signs(plant.mistake(r, words, code)[2], 0, about)[0] - right) for _ in range(300))
    print(n, "of 300")
    assert 60 < n < 240


def test_the_plugin():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "needless.look", "crowd", "-k", "gives_up"], cwd=os.path.join(HERE, ".."), env=os.environ | dict(PYTHONPATH="."),
                       capture_output=True, text=True)
    assert r.returncode == 0 and "programs, 0 with something that has no use" in r.stdout, r.stdout[-800:]
