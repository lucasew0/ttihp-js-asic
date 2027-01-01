"""The bit-engine stays astir: every progress lemma holds on the base chip, and each planted
liveness fault makes the matching lemma fail -- so the proof is known to bite."""

import os
import tempfile

import pytest

from lib.rtl import Rtl
from astir import FIFO, FILE, TOP, check, lemmas, load, prove_all

HERE = os.path.dirname(__file__)
SRC = os.path.join(HERE, "..", "..", "src")
ORIG = open(os.path.join(SRC, FILE)).read()


def patched(old, new):
    """Load the bit-engine with one text substitution applied (a planted fault)."""
    assert ORIG.count(old) == 1, "anchor not unique -- the RTL moved"
    text = ORIG.replace(old, new)
    assert text != ORIG
    d = tempfile.mkdtemp()
    open(os.path.join(d, FILE), "w").write(text)
    # the FIFO module is read unchanged from src so the cut still resolves
    return Rtl([os.path.join(d, FILE), os.path.join(SRC, FIFO)], TOP, cut=("braavos_fifo",))


def test_every_lemma_names_a_property():
    # guards against a silently-empty proof
    names = lemmas(load())
    assert len(names) >= 8
    assert "no_silent_stall" in names and "pc_never_wild" in names


@pytest.mark.parametrize("name", list(lemmas(load())))
def test_lemma_holds_on_the_base_chip(name):
    assert check(name, load()) is True


def test_all_lemmas_hold_together():
    held = prove_all(load())
    assert "no_silent_stall" in held and "divider_counts_down" in held


# --- planted faults: each must make its matching lemma FAIL ------------------------------

# A divider that never counts down: a tick never arrives, the engine freezes with the line idle.
def test_frozen_divider_is_caught():
    p = patched("div_cnt <= div_cnt - 16'd1;", "div_cnt <= div_cnt;")
    assert check("divider_counts_down", p) is False


# A delay slot that never drains: the engine sits in a delay forever.
def test_frozen_delay_is_caught():
    p = patched("if (dly_cnt != 5'd0) dly_n = dly_cnt - 5'd1;",
                "if (dly_cnt != 5'd0) dly_n = dly_cnt;")
    assert check("delay_drains", p) is False


# A SET that holds the PC instead of advancing -- an unconditional op that silently stalls.
def test_set_that_stalls_is_caught():
    p = patched("if (arg[4 + k]) lane_n[k] = arg[k];\n          dly_n = {2'd0, dly}; pc_n = next_pc_seq;",
                "if (arg[4 + k]) lane_n[k] = arg[k];\n          dly_n = {2'd0, dly}; pc_n = pc;")
    assert check("no_silent_stall", p) is False


# A HALT that does not stop the engine.
def test_halt_that_does_not_stop_is_caught():
    p = patched("4'd6: run_n = 1'b0; // HALT", "4'd6: run_n = run; // HALT")
    assert check("halt_stops", p) is False


# A JMP to a target one past where the instruction points -- the PC wanders off.
def test_wild_jump_target_is_caught():
    p = patched("pc_n = jmp_taken ? instr[5:0] : next_pc_seq;",
                "pc_n = jmp_taken ? (instr[5:0] + 6'd1) : next_pc_seq;")
    assert check("pc_never_wild", p) is False


# A CTL op that jumps to a fixed wild address instead of advancing/halting/blocking.
def test_ctl_wild_target_is_caught():
    p = patched("dly_n = {2'd0, dly}; pc_n = next_pc_seq;\n          case (arg[7:4])",
                "dly_n = {2'd0, dly}; pc_n = 6'd63;\n          case (arg[7:4])")
    assert check("ctl_advances_halts_or_blocks", p) is False


# A WAIT that jumps to the instruction's target field instead of holding or stepping.
def test_wait_that_jumps_is_caught():
    p = patched("pc_n  = next_pc_seq;", "pc_n  = instr[5:0];")
    assert check("wait_holds_or_steps", p) is False
