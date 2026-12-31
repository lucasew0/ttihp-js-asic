"""python -m late --old DIR: only what reads LATE can tell the engine from the one before it (DIR: the Verilog before the change)."""

import argparse
import os
import sys

import z3

from lib.prove import Counterexample, Undecided, run_jobs, valid
from lib.rtl import Rtl

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")


def same(old, asks=False):
    """One clock of both engines from the same state, for every input except the instruction JMP late (before: never taken)."""
    new, ref = (Rtl([os.path.join(d, f) for f in ("braavos_bit_engine.v", "braavos_fifo.v")], "braavos_bit_engine", prefix="x")
                for d in (SRC, old))
    if set(new.state) - set(ref.state) != {"starved", "late"}:
        raise Undecided("unexpected registers")
    i = new.inputs
    other = [] if asks else [z3.Not(z3.And(z3.Extract(15, 13, i["instr"]) == 0, z3.Extract(11, 8, i["instr"]) == 11))]
    for n, t in ref.next.items():
        valid(t == new.next[n], other)
    for n, t in ref.outputs.items():
        if n == "csr_rdata":                                    # the flag is read in two places that were 0
            late = z3.ZeroExt(15, new.state["late"])
            t = t | z3.If(i["csr_addr"] == 11, late << 14, z3.If(i["csr_addr"] == 14, late << 4, z3.BitVecVal(0, 16)))
        valid(t == new.outputs[n], other)
    return 0


def control(old):
    try:
        same(old, True)
    except Counterexample:
        return 0
    raise Undecided("equal with JMP late: the comparison sees nothing")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--old", required=True)
    a = p.parse_args()
    sys.exit(0 if run_jobs([("without JMP late and the two flag bits, the engine is the one it was", same, (a.old,)),
                            ("control: JMP late tells them apart", control, (a.old,))]) else 1)
