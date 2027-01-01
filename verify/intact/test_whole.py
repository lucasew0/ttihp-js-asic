"""The queue is a queue on every clock, and faults on the clocks that intact.py doesn't name are noticed."""

import os

import pytest
from whole import FILE, SRC, claims, load, noticed_by

from lib.prove import valid

with open(os.path.join(SRC, FILE)) as f:
    ORIG = f.read()
EDGE = "  always @(posedge clk) begin\n    if (do_push) begin"
POP, COUNT = "      if (do_pop)  rp <= rp + 2'd1;", "cnt <= cnt + {2'b00, do_push} - {2'b00, do_pop};"

FAULTS = {
    "an idle clock loses the newest word": (COUNT, "cnt <= (!push && !pop && cnt == 3'd3) ? 3'd2 : cnt + {2'b00, do_push} - {2'b00, do_pop};"),
    "an idle clock changes a word": (EDGE, "  always @(posedge clk) begin\n    if (!push && !pop && cnt == 3'd4) mem2 <= wdata; else if (do_push) begin"),
    "an idle clock turns the queue": (POP, "      if (do_pop || (!push && cnt == 3'd2))  rp <= rp + 2'd1;"),
    "push and pop while empty: the word is lost": ("wire do_push = push && (cnt != 3'd4);", "wire do_push = push && (cnt != 3'd4) && !(pop && cnt == 3'd0);"),
    "push and pop while empty: the head moves": (POP, "      if (do_pop || (pop && push && cnt == 3'd0))  rp <= rp + 2'd1;"),
    "push and pop while full: the new word overwrites one": (EDGE, "  always @(posedge clk) begin\n    if (push && pop && cnt == 3'd4) mem1 <= wdata; else if (do_push) begin"),
    "push and pop while full: two words go": (POP, "      if (do_pop)  rp <= rp + ((push && cnt == 3'd4) ? 2'd2 : 2'd1);"),
    "a push while full": ("wire do_push = push && (cnt != 3'd4);", "wire do_push = push;"),
    "a pop while empty": ("wire do_pop  = pop  && (cnt != 3'd0);", "wire do_pop  = pop;"),
}


@pytest.mark.parametrize("name", list(claims(load())))
def test_the_queue_is_a_queue(name):
    valid(*claims(load())[name])


@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_fault_is_noticed(fault, tmp_path):
    old, new = FAULTS[fault]
    assert ORIG.count(old) == 1
    (tmp_path / FILE).write_text(ORIG.replace(old, new))
    assert noticed_by(load(str(tmp_path)))
