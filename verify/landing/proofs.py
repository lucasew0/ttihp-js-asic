"""python landing/proofs.py: the Verilog of the new WAITEV does what landing.py says, in every state; and a program that doesn't use the new bits can't tell it from the chip that
we have: from every state, whatever comes in, both do the same clock (`same`). Control: without that assumption they part."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import prove.parts as parts  # noqa: E402
from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from landing import Landing  # noqa: E402
from prove.top import MEMORIES, load  # noqa: E402

SRC, OLD = os.environ["VERIFY_SRC"], os.path.join(HERE, "../../src")
WAITEV, ASLEEP = 11, 5


def as_written(phase, op):
    parts.ByteEngine = Landing
    return parts.byte_engine(SRC, phase, op)


def old_word(ir):
    return z3.Or(z3.Extract(15, 12, ir) != WAITEV, z3.Extract(11, 8, ir) == 0)


def same(assume=True):
    """The whole chip. The program never holds a WAITEV with the new bits: neither the word that is carried out nor any word that is fetched"""
    a, b = load(OLD, MEMORIES), load(SRC, MEMORIES)
    asleep = lambda at: z3.Implies(z3.UGE(at["u_be.state"], ASLEEP), z3.Extract(15, 12, at["u_be.ir"]) == WAITEV)
    known = [asleep(b.state)] + [old_word(b.state["u_be.ir"])] * assume
    valid(asleep(b.next), known)                                    # it sleeps only in a WAITEV
    assert set(a.next) == set(b.next) and set(a.outputs) == set(b.outputs)
    for n in sorted(a.next):
        valid(a.next[n] == b.next[n], known)
    for n in a.outputs:
        valid(a.outputs[n] == b.outputs[n], known)
    if assume:                                                      # the word stays an old one, if every word that comes is one
        comes = b.next["u_be.ir"]
        fetched = z3.And(b.state["u_be.state"] == 1, comes != b.state["u_be.ir"])
        valid(z3.Or(fetched, old_word(comes)), known)
    return 0


def stopped(src=SRC):
    """Asleep and stopped by the host, it begins nothing: no word is taken out of a queue"""
    m = parts.load(src, "braavos_byte_engine")
    asleep = z3.And(m.state["state"] == ASLEEP, m.inputs["run"] == 0, m.state["bus_req"] == 0)
    valid(z3.Implies(asleep, m.next["bus_req"] == 0))
    return 0


def control():
    try:
        same(False)
    except Counterexample:
        return 0
    raise Counterexample("nobody can tell the new WAITEV from the old one")


def jobs():
    out = [(f"byte-engine: {n}", as_written, (2, k)) for k, n in enumerate(parts.OPS)]
    out += [(f"byte-engine: {n}", as_written, (k, None)) for k, n in ((0, "fetch"), (1, "fetch wait"), (3, "bus"), (4, "bus wait"), (5, "sleep"))]
    return out + [("old programs", same, ()), ("stopped, it takes no word", stopped, ()), ("control: with the new bits", control, ())]


if __name__ == "__main__":
    load(OLD, MEMORIES), load(SRC, MEMORIES)
    sys.exit(not run_jobs(jobs()))
