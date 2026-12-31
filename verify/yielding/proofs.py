"""python yielding/proofs.py: the Verilog of the new OUT does what yielding.py says, in every state; and a program that doesn't use the new bits can't tell it from the chip that we
have: from every state, whatever comes in, both do the same clock (`same`). Control: with the new bits they part."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import prove.engine as engine  # noqa: E402
from design import FIXES  # noqa: E402
from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from yielding import Yielding  # noqa: E402

SRC, OLD = os.environ["VERIFY_SRC"], os.path.join(HERE, "../../src")


def as_written(job, args):
    engine.M.Engine = Yielding
    return getattr(engine, job)(*args)


def same(assume=True):
    """An OUT of the shift register without the two bits, or any other instruction"""
    a, b = engine.load(OLD), engine.load(SRC)
    i = b.inputs["instr"]
    field = lambda hi, lo: z3.Extract(hi, lo, i)
    known = [z3.Or(field(15, 13) != 2, field(5, 4) != 0, field(2, 1) == 0)] * assume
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
    raise Counterexample("nobody can tell the new OUT from the old one")


def silent():
    """In every state: an uncoded `out ... yield` never pulls the line of an engine that has lost, and `look` never says "lost" to one whose bit before was a 0"""
    r = engine.load(SRC)
    nxt = {n: r.subst(t, {**engine.QUIET, "tick": 1}) if "tick" in r.inputs else r.subst(t, engine.QUIET) for n, t in r.next.items()}
    i, s = r.inputs["instr"], r.state
    uncoded = [z3.Extract(15, 13, i) == 2, z3.Extract(5, 4, i) == 0, z3.Extract(1, 0, s["cfg_code"]) == 0, z3.Extract(2, 2, s["cfg_ss"]) == 0, z3.Extract(12, 11, i) == 0]
    lane = z3.ZeroExt(2, z3.Extract(7, 6, i))
    at = lambda v: z3.Extract(0, 0, z3.LShR(v, lane))
    ran = nxt["tx_cnt"] != s["tx_cnt"]                              # it put out a bit
    valid(z3.Implies(z3.And(ran, z3.Extract(1, 1, i) == 1, s["coll"] == 1), at(nxt["lane_val"]) == 1), uncoded)
    valid(z3.Implies(z3.And(at(s["lane_val"]) == 0, s["coll"] == 0), nxt["coll"] == 0), uncoded)
    return 0


def jobs():
    out = [(n, as_written, (f.__name__, args)) for n, f, args in engine.jobs(SRC, FIXES)]
    return out + [("old programs", same, ()), ("silent after a loss", silent, ()), ("control: with the new bits", control, ())]


if __name__ == "__main__":
    engine.load(OLD), engine.load(SRC)
    sys.exit(not run_jobs(jobs()))
