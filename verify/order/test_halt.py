"""The halt of the byte-engine: the fault, that it never ends by itself, and that the repair changes nothing else. For all states, with z3."""

import functools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

import z3  # noqa: E402

import order  # noqa: E402
from lib.rtl import Rtl  # noqa: E402

FETCH, FWAIT, EXEC = 0, 1, 2


@functools.cache
def engine(repaired):
    files = order.repaired() if repaired else order.CHIP
    return Rtl([f for f in files if f.endswith("braavos_byte_engine.v")], "braavos_byte_engine", prefix="new_" if repaired else "old_")


def answer(*facts):
    s = z3.Solver()
    s.add(*facts)
    return s.check()


def running(run, halted, start, stop):
    """be_run in project.v: a halt clears it, a start or stop written on the same clock is stronger"""
    return z3.If(stop, z3.BitVecVal(0, 1), z3.If(start, z3.BitVecVal(1, 1), z3.If(halted == 1, z3.BitVecVal(0, 1), run)))


def two_chips(quiet):
    """Old and repaired byte-engine side by side, with the same inputs. Is there a step from "the same" to "not the same"?
    quiet: nobody writes a start on the clock on which the byte-engine reports its halt."""
    old, new = engine(False), engine(True)
    start, stop = z3.Bools("start stop")
    shared = [n for n in new.state]
    assert set(old.state) - set(shared) == {"hlt"}

    def same(a, b, a_run, b_run):
        return z3.And(a_run == b_run, *[a[n] == b[n] for n in shared], z3.Implies(a["halted"] == 1, z3.And(a["hlt"] == 1, a["state"] == FETCH, a["bus_req"] == 0)),
                      z3.Implies(z3.And(a["hlt"] == 1, a["halted"] == 0), a_run == 0),
                      z3.Implies(z3.Or(a["state"] == FWAIT, a["state"] == EXEC), a["bus_req"] == 0))
    facts = [old.inputs[n] == new.inputs[n] for n in new.inputs if n[0] != "$"]        # $: what register 0 would hold, free in both
    after = [running(e.inputs["run"], e.state["halted"], start, stop) for e in (old, new)]
    facts += [same(old.state, new.state, old.inputs["run"], new.inputs["run"]), z3.Not(same(old.next, new.next, *after))]
    if quiet:
        facts.append(z3.Not(z3.And(start, z3.Not(stop), old.state["halted"] == 1)))
    return answer(*facts)


def test_the_repair_changes_nothing_else():
    """by induction over the clocks: the same in every register and output for ever, unless a start meets the halt"""
    assert two_chips(quiet=True) == z3.unsat
    old, new = engine(False), engine(True)                  # and a reset, from whatever state, begins it
    assert answer(old.inputs["rst"] == 1, new.inputs["rst"] == 1,
                  z3.Not(z3.And(old.next["hlt"] == 0, *[z3.And(e.next["halted"] == 0, e.next["state"] == FETCH, e.next["bus_req"] == 0) for e in (old, new)],
                                *[old.next[n] == new.next[n] for n in new.state]))) == z3.unsat


def test_and_there_it_does():
    """the control: with that one meeting allowed the two chips do part"""
    assert two_chips(quiet=False) == z3.sat


def dead(e, run):
    return z3.And(e["state"] == FETCH, e["bus_req"] == 0, e["halted"] == 0, e["hlt"] == 1, run == 1)


def test_the_old_chip_sleeps_for_ever():
    """from there no input wakes it, further starts do not either, until a stop or a reset; all the while it says that it runs"""
    old = engine(False)
    start = z3.Bool("start")
    after = running(old.inputs["run"], old.state["halted"], start, z3.BoolVal(False))
    assert answer(dead(old.state, old.inputs["run"]), old.inputs["rst"] == 0, z3.Not(dead(old.next, after))) == z3.unsat
    # and this is how it gets there: a start on the clock of the halt
    assert answer(old.state["halted"] == 1, old.state["hlt"] == 1, old.state["state"] == FETCH, old.state["bus_req"] == 0, old.inputs["run"] == 1,
                  old.inputs["rst"] == 0, z3.Not(dead(old.next, running(old.inputs["run"], old.state["halted"], z3.BoolVal(True), z3.BoolVal(False))))) == z3.unsat


def test_the_repaired_chip_goes_on():
    """whenever it is told to run and has not just halted, it asks for its next instruction"""
    new = engine(True)
    assert answer(new.state["state"] == FETCH, new.state["bus_req"] == 0, new.state["halted"] == 0, new.inputs["run"] == 1, new.inputs["rst"] == 0,
                  new.next["bus_req"] != 1) == z3.unsat
