"""python ontime/proofs.py: the Verilog of the two new waits does what ontime.py says, in every state; and a program that doesn't use them can't tell the chip from the one that we have:
from every state, whatever comes in, both do the same clock (`same`). Control: with the new waits they part."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import prove.engine as engine  # noqa: E402
from design import FIXES  # noqa: E402
from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from lib.sym import Sym  # noqa: E402
from ontime import OnTime  # noqa: E402

SRC, OLD = os.environ["VERIFY_SRC"], os.path.join(HERE, "../../src")


def as_written(job, args):
    engine.M.Engine = OnTime
    OnTime.now = Sym(engine.load(SRC).inputs["now"])
    return getattr(engine, job)(*args)


def same(assume=True):
    """Any instruction but a WAIT for source 5 or 6"""
    a, b = engine.load(OLD), engine.load(SRC)
    i = b.inputs["instr"]
    known = [z3.Or(z3.Extract(15, 13, i) != 1, z3.And(z3.Extract(3, 0, i) != 5, z3.Extract(3, 0, i) != 6))] * assume
    assert set(a.next) == set(b.next) and set(a.outputs) == set(b.outputs)
    for n in sorted(a.next):
        valid(a.next[n] == b.next[n], known)
    for n in a.outputs:
        valid(a.outputs[n] == b.outputs[n], known)
    return 0


def control():
    try:
        same(False)
    except Counterexample:
        return 0
    raise Counterexample("nobody can tell the new waits from the old ones")


def punctual():
    """In every state: an engine that waits for a moment not further away than 32,767 clocks goes on exactly in that clock, never before, and then without an error"""
    r = engine.load(SRC)
    nxt = {n: r.subst(t, engine.QUIET) for n, t in r.next.items()}
    i, s = r.inputs["instr"], r.state
    pop = r.subst(r.outputs["u_txf.pop"], engine.QUIET)
    left = r.inputs["u_txf.rdata"] - r.inputs["now"]
    ahead = z3.And(z3.UGE(left, 1), z3.ULE(left, 32768))
    waits = [z3.Extract(15, 13, i) == 1, z3.Extract(3, 0, i) == 5, s["run"] == 1, s["dly_cnt"] == 0, r.inputs["u_txf.empty"] == 0]
    valid((pop == 1) == z3.Not(ahead), waits)
    valid(z3.Implies(left == 0, z3.And(pop == 1, nxt["err"] == s["err"])), waits)
    valid(z3.Implies(ahead, z3.And(nxt["pc"] == s["pc"], nxt["lane_val"] == s["lane_val"], nxt["err"] == s["err"])), waits)
    return 0


def jobs():
    out = [(n, as_written, (f.__name__, args)) for n, f, args in engine.jobs(SRC, FIXES)]
    return out + [("old programs", same, ()), ("punctual", punctual, ()), ("control: with the new waits", control, ())]


if __name__ == "__main__":
    engine.load(OLD), engine.load(SRC)
    sys.exit(not run_jobs(jobs()))
