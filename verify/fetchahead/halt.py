"""python -m fetchahead.halt --old DIR: what the repair of the halt changes, for all states and inputs (DIR: the Verilog before it).

The byte-engine used to remember in a register, hlt, that it had halted, until its run bit fell. A start on the very clock on
which the run bit falls keeps that bit up, and hlt stayed: the chip said that it runs and did nothing, until a stop or a reset.
1. same: unless a start meets the halt, old and new are the same on every clock, for ever.
2. dead: after such a start nothing but a stop or a reset wakes the old one. 3. control: with it allowed, the two do part."""

import argparse
import os
import sys

import z3

from lib.prove import Counterexample, Undecided, run_jobs, valid
from lib.rtl import Rtl

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
NAME = "braavos_byte_engine"


def load(src, prefix):
    return Rtl([os.path.join(src, NAME + ".v")], NAME, prefix=prefix)


def run_bit(run, halted, start, stop):
    """be_run in project.v: a halt clears it, a start or a stop written on the same clock is stronger."""
    return z3.If(stop, z3.BitVecVal(0, 1), z3.If(start, z3.BitVecVal(1, 1), run & ~halted))


def same(src, old, meet=False):
    a, b = load(old, "old_"), load(src, "new_")
    assert set(a.state) - set(b.state) == {"hlt"} and not set(b.state) - set(a.state)
    start, stop = z3.Bools("start stop")

    def alike(x, y, x_run, y_run):
        return z3.And(x_run == y_run, *[x[n] == y[n] for n in y], z3.Implies(x["halted"] == 1, x["hlt"] == 1),
                      z3.Implies(z3.And(x["hlt"] == 1, x["halted"] == 0), x_run == 0))
    lines = [a.inputs[n] == b.inputs[n] for n in b.inputs if n[0] != "$"]        # $: what register 0 would hold
    now = alike(a.state, b.state, a.inputs["run"], b.inputs["run"])
    after = alike(a.next, b.next, *[run_bit(e.inputs["run"], e.state["halted"], start, stop) for e in (a, b)])
    apart = [] if meet else [z3.Not(z3.And(start, z3.Not(stop), a.state["halted"] == 1))]
    first = [a.inputs["rst"] == 1]
    valid(z3.And([a.next[n] == b.next[n] for n in b.state] + [a.next["hlt"] == 0, a.next["halted"] == 0]), lines + first)
    valid(after, lines + [now, a.inputs["rst"] == 0] + apart)
    valid(z3.And([a.outputs[n] == b.outputs[n] for n in b.outputs]), lines + [now])
    return 0


def control(src, old):
    try:
        same(src, old, meet=True)
    except Counterexample:
        return 0
    raise Undecided("they do not part")


def dead(old):
    a, start = load(old, "old_"), z3.Bool("start")
    asleep = lambda s, run: z3.And(s["hlt"] == 1, s["halted"] == 0, s["have"] == 0, s["f1"] == 0, s["f2"] == 0, s["bus_req"] == 0, run == 1)
    valid(asleep(a.next, run_bit(a.inputs["run"], a.state["halted"], start, z3.BoolVal(False))),
          [asleep(a.state, a.inputs["run"]), a.inputs["rst"] == 0])
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=SRC)
    p.add_argument("--old", required=True)
    src, old = vars(p.parse_args()).values()
    sys.exit(0 if run_jobs([("same unless a start meets the halt", same, (src, old)), ("control: they part there", control, (src, old)),
                            ("the old one stays dead", dead, (old,))], 3) else 1)
