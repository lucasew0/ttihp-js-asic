"""The engine queue is a faithful FIFO: every lemma holds on the base chip, and each planted fault
(an overflow, an underflow, a skipped read pointer, a misplaced write, a wrong head, a wrong level)
makes the matching lemma fail -- so the proof is known to bite."""

import os
import tempfile

import pytest

from lib.rtl import Rtl
from intact import FILE, TOP, check, lemmas, load, prove_all

ORIG = open(os.path.join(os.path.dirname(__file__), "..", "..", "src", FILE)).read()


def patched(old, new):
    assert ORIG.count(old) == 1, "anchor not unique -- the RTL moved"
    text = ORIG.replace(old, new)
    assert text != ORIG
    d = tempfile.mkdtemp()
    open(os.path.join(d, FILE), "w").write(text)
    return Rtl([os.path.join(d, FILE)], TOP)


def test_every_lemma_names_a_property():
    names = lemmas(load())
    assert len(names) >= 20
    assert "no_overflow" in names and "pop_shifts_entry_0" in names and "push_appends_at_0" in names


@pytest.mark.parametrize("name", list(lemmas(load())))
def test_lemma_holds_on_the_base_chip(name):
    assert check(name, load()) is True


def test_all_lemmas_hold_together():
    held = prove_all(load())
    assert len(held) == len(lemmas(load()))


# --- planted faults --------------------------------------------------------------------------

def test_overflow_is_caught():
    # a push that is never blocked when full overruns the queue
    p = patched("wire do_push = push && (cnt != 3'd4);", "wire do_push = push;")
    assert check("no_overflow", p) is False


def test_underflow_is_caught():
    # a pop that is never blocked when empty underruns the count
    p = patched("wire do_pop  = pop  && (cnt != 3'd0);", "wire do_pop  = pop;")
    assert check("no_underflow", p) is False or check("count_in_range", p) is False


def test_a_skipped_read_pointer_is_caught():
    # the read pointer jumps by two, so a pop drops two words instead of one
    p = patched("if (do_pop)  rp <= rp + 2'd1;", "if (do_pop)  rp <= rp + 2'd2;")
    assert check("pop_only_counts_down", p) is False


def test_a_misplaced_write_is_caught():
    # the write pointer is off by one, so a push lands in the wrong slot
    p = patched("wire [1:0] wp = rp + cnt[1:0];", "wire [1:0] wp = rp + cnt[1:0] + 2'd1;")
    assert any(check(f"push_appends_at_{k}", p) is False for k in range(4))


def test_a_wrong_head_is_caught():
    # swap two arms (so every register is still read and none is pruned as dead)
    p = patched("(rp == 2'd0) ? mem0 : (rp == 2'd1) ? mem1 :", "(rp == 2'd0) ? mem1 : (rp == 2'd1) ? mem0 :")
    assert check("read_data_is_the_head", p) is False


def test_a_wrong_level_is_caught():
    p = patched("assign level = cnt;", "assign level = cnt + 3'd1;")
    assert check("flags_tell_the_truth", p) is False
