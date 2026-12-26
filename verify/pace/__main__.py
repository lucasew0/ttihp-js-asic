"""python -m pace --old DIR: with pace off, the engine is the one it was (DIR: the Verilog before the change)."""

import argparse
import os
import sys

import z3

from lib.prove import Counterexample, run_jobs, valid
from lib.rtl import Rtl

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")


def same_when_off(old, loose=False):
    """One clock of the new and the old engine from the same state, SSCFG[5:4] zero and kept zero."""
    new, ref = (Rtl([os.path.join(d, f) for f in ("braavos_bit_engine.v", "braavos_fifo.v")], "braavos_bit_engine", prefix="x")
                for d in (SRC, old))
    if set(new.state) - set(ref.state) != {"pace_go"}:
        raise Counterexample("unexpected registers")
    ss = new.state["cfg_ss"]
    off = [] if loose else [z3.Extract(5, 4, ss) == 0]
    i = new.inputs
    quiet = z3.Or(i["csr_we"] == 0, i["csr_addr"] != 10, z3.Extract(5, 4, i["csr_wdata"]) == 0)
    put = [(ref.state["cfg_ss"], z3.Extract(3, 0, ss))]         # the old register is the low part of the new one
    for n, t in ref.next.items():
        n_new = z3.Extract(3, 0, new.next[n]) if n == "cfg_ss" else new.next[n]
        valid(z3.substitute(t, *put) == n_new, off)
    for n, t in ref.outputs.items():
        valid(z3.substitute(t, *put) == new.outputs[n], off)
    valid(z3.Extract(5, 4, new.next["cfg_ss"]) == 0, off + [quiet])
    return 0


def loose(old):
    try:
        same_when_off(old, True)
    except Counterexample:
        return 0
    raise Counterexample("equal with pace on: the comparison sees nothing")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--old", required=True)
    a = p.parse_args()
    sys.exit(0 if run_jobs([("switched off, the engine is the one it was", same_when_off, (a.old,)),
                            ("control: switched on, it differs", loose, (a.old,))]) else 1)
