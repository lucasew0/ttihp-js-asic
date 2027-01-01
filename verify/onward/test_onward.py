"""The byte-engine goes on: every progress lemma holds on the base chip, and two planted
liveness faults each make the matching lemma fail -- so the proof is known to bite."""

import os
import tempfile

import pytest

from lib.rtl import Rtl
from onward import FILE, TOP, check, lemmas, load, prove_all

ORIG = open(os.path.join(os.path.dirname(__file__), "..", "..", "src", FILE)).read()


def patched(old, new):
    """Load the byte-engine with one text substitution applied (a planted fault)."""
    assert old in ORIG, "anchor not found -- the RTL moved"
    text = ORIG.replace(old, new)
    assert text != ORIG
    d = tempfile.mkdtemp()
    open(os.path.join(d, FILE), "w").write(text)
    return Rtl([os.path.join(d, FILE)], TOP)


def test_every_lemma_names_a_property():
    # guards against a silently-empty proof
    assert len(lemmas(load())) >= 9
    assert "no_silent_stall" in lemmas(load())


@pytest.mark.parametrize("name", list(lemmas(load())))
def test_lemma_holds_on_the_base_chip(name):
    assert check(name, load()) is True


def test_all_lemmas_hold_together():
    held = prove_all(load())
    assert "no_silent_stall" in held


# ---- controls: a real liveness fault must be caught ----

def test_a_frozen_exec_is_caught():
    # make an ALU instruction loop in S_EXEC forever instead of retiring.
    r = patched("        S_EXEC: begin\n          state <= S_FETCH;",
                "        S_EXEC: begin\n          state <= (op == 4'd0) ? S_EXEC : S_FETCH;")
    assert check("exec_advances", r) is False
    assert check("no_silent_stall", r) is False


def test_a_broken_waitev_wake_is_caught():
    # an engine that waits on event bit 0 can now never wake: a silent stall.
    r = patched("if ((events & i8) != 8'd0) state <= S_FETCH;",
                "if ((events & i8) != 8'd1) state <= S_FETCH;")
    assert check("waitev_wakes", r) is False
    assert check("no_silent_stall", r) is False
