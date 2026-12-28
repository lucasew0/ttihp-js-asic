"""Proofs on `src/braavos_fifo.v` itself, for every value its registers can hold.

    python verify/flips/queue_proof.py [directory with braavos_fifo.v]

"In step" means that the place to write next is the place to read next plus the number of words held."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from lib.rtl import Rtl  # noqa: E402


def always(claim, *given):
    s = z3.Solver()
    s.add(*given, z3.Not(claim))
    return s.check() == z3.unsat


def facts(src):
    r = Rtl([os.path.join(src, "braavos_fifo.v")], "braavos_fifo")
    live = r.inputs["rst"] == 0
    cnt, rp = r.state["cnt"], r.state["rp"]
    low = z3.Extract(1, 0, cnt)
    if "wp" not in r.state:
        return {"no pointer that could be out of step": True}
    off = lambda s: s["wp"] - s["rp"] - z3.Extract(1, 0, s["cnt"])  # noqa: E731
    out = {"in step stays in step": always(off(r.next) == 0, live, off(r.state) == 0),
           "out of step stays out of step, whatever is pushed or popped": always(off(r.next) == off(r.state), live)}
    # seven reads with nothing written, then one idle clock
    at = dict(r.state)
    for k in range(8):
        step = [(r.inputs[n], z3.BitVecVal(v, r.inputs[n].size())) for n, v in (("rst", 0), ("push", 0), ("pop", int(k < 7)))]
        now = [(r.state[n], at[n]) for n in r.state]
        at = {n: z3.substitute(r.next[n], *step, *now) for n in r.state}
    out["seven reads and an idle clock leave it empty"] = always(at["cnt"] == 0)
    out["and in step"] = always(off(at) == 0)
    return out


def same(old, new):
    """The new queue does on every clock what the old one does, from every state a reset can lead to."""
    a = Rtl([os.path.join(old, "braavos_fifo.v")], "braavos_fifo", prefix="a")
    b = Rtl([os.path.join(new, "braavos_fifo.v")], "braavos_fifo", prefix="b")
    given = [a.inputs[n] == b.inputs[n] for n in a.inputs] + [a.state[n] == b.state[n] for n in b.state]
    given.append(a.state["wp"] == a.state["rp"] + z3.Extract(1, 0, a.state["cnt"]))
    kept = a.next["wp"] == a.next["rp"] + z3.Extract(1, 0, a.next["cnt"])
    return always(z3.And([a.outputs[n] == b.outputs[n] for n in a.outputs] + [a.next[n] == b.next[n] for n in b.state] + [kept]), *given)


if __name__ == "__main__":
    for what, yes in facts(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "../../src")).items():
        print("yes" if yes else "NO ", what)
    if len(sys.argv) > 2:
        print("yes" if same(sys.argv[2], sys.argv[1]) else "NO ", "same as", sys.argv[2], "after a reset")
