"""python -m store [--src DIR]: the program store, which is made of latches, keeps what was written.

The other proofs take the store's words as inputs, and the random programs run on a copy made of flops (../fuzz/store_flops.v).
Here the latches themselves are followed, half a clock at a time. What is asked of them, for every address and every word:

    what a reader sees at the end of a clock is what it saw at the end of the clock before, unless that word was written
    two rising edges ago; then it is what was written.

The latches start with anything at all, and after two clocks the claim must hold. Every moment in the life of a chip is such a
moment, so it holds for ever. The inputs may do anything while the clock is high; only what they are when it rises counts.
The copy made of flops keeps the same rule, so the two can't be told apart."""

import argparse
import os
import re
import sys
import tempfile

import z3

from lib.prove import Counterexample, Undecided, run_jobs, valid
from lib.rtl import Rtl

HERE = os.path.dirname(os.path.abspath(__file__))
FLOPS = os.path.join(HERE, "..", "fuzz", "store_flops.v")
WARM = 2                                # clocks until nothing of the unknown start is left but the words


def keeps(path):
    r = Rtl([path], "braavos_store", phases=True)
    state = dict(r.state)
    at = z3.BitVec("at", 5)             # the word that is watched
    ins, seen = [], []
    for n in range(WARM + 3):
        for clk in (1, 0):
            now = {k: z3.BitVec(f"{k}_{n}_{clk}", v.size()) for k, v in r.inputs.items() if k != "clk"}
            now["clk"] = z3.BitVecVal(clk, 1)
            if clk == 0:
                seen.append(z3.simplify(r.subst(r.outputs["rdata"], {**now, "raddr": at, **state})))
            state = {k: z3.simplify(r.subst(t, {**now, **state})) for k, t in r.next.items()}
        ins.append(now)                 # as they are when the clock rises
    n = WARM + 1
    w = ins[n - 1]                      # taken at the rising edge that begins clock n; the word is open while clock n + 1 is high
    valid(seen[n + 1] == z3.If(z3.And(w["we"] == 1, w["waddr"] == at), w["wdata"], seen[n]), [])
    return 0


BREAK = {
    "the gate has no latch of its own": (r"if \(!clk\) en_l = en;", "en_l = en;"),
    "the word's data does not wait for the clock": (r"if \(!clk\) wdata_l = wdata_q;", "wdata_l = wdata;"),
    "two words open at once": (r"waddr_q == w\)", "waddr_q[3:0] == (w & 15))"),
}


def control(path, name):
    was, now = BREAK[name]
    with tempfile.TemporaryDirectory() as d:
        text, n = re.subn(was, now, open(path).read())
        if n != 1:
            raise Undecided("nothing to break here: " + name)
        broken = os.path.join(d, "braavos_store.v")
        open(broken, "w").write(text)
        try:
            keeps(broken)
        except Counterexample:
            return 0
    raise Counterexample("the proof accepts a broken store: " + name)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=os.path.join(HERE, "..", "..", "src"))
    path = os.path.join(os.path.abspath(p.parse_args().src), "braavos_store.v")
    jobs = [("the program store keeps what was written", keeps, (path,)), ("so does its copy made of flops", keeps, (FLOPS,))]
    jobs += [("control: " + n, control, (path, n)) for n in BREAK]
    sys.exit(0 if run_jobs(jobs, 4) else 1)
