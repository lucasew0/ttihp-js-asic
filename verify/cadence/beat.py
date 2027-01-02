"""Proof in one claim: the clock divider keeps its beat, for every setting, for ever, and also when the setting changes while it runs.

Count in 256ths of a clock. Let

    left = 256 * div_cnt + frac_acc        what is left until the next tick, and 255/256 at most on top
    step = 256 * DIV + DIV_FRAC            what a tick should take (DIV_INT 0 means 1)

On every clock of a running engine that nobody starts, stops or brings back in step with an edge

    left' = left - 256 + (step on a tick, else 0)

That is all of the divider. Add it up from one start over n ticks to the next: at a tick div_cnt is 1, so left is 256 + frac_acc, and

    256 * clocks = (sum of the n steps) - (frac_acc at the end - frac_acc at the start)

After a start frac_acc is 0 and the first tick comes on the next clock. So tick n comes 0 to 255/256 of a clock before its ideal time, never after it,
and no error is ever carried on. Nothing is said about WAIT with RESYNC and the clock recovery (DPLL): they begin the tick anew on purpose.

One setting breaks it: DIV_INT 65535 with a fraction, where div_cnt goes round. The manual's largest DIV_INT is far below."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from lib.prove import Counterexample, valid  # isort: skip
from lib.rtl import Rtl  # isort: skip

SRC = os.environ.get("VERIFY_SRC") or os.path.join(HERE, "..", "..", "src")
FILE = "braavos_bit_engine.v"
OP_WAIT = 1


def load(src=None):
    return Rtl([os.path.join(src or SRC, FILE), os.path.join(SRC, "braavos_fifo.v")], "braavos_bit_engine", cut=("braavos_fifo",))


def claims(r, whole=False):
    """name -> (claim, assumptions); whole: also the setting that is left out"""
    s, n, i = r.state, r.next, r.inputs
    wide = lambda v: z3.ZeroExt(32 - v.size(), v)
    frac = lambda x: x["frac_acc"] if "frac_acc" in x else z3.BitVecVal(0, 8)       # Yosys drops a register that nothing reads
    left = lambda x: 256 * wide(x["div_cnt"]) + wide(frac(x))
    step = 256 * z3.If(s["cfg_div_int"] == 0, 1, wide(s["cfg_div_int"])) + wide(s["cfg_div_frac"])
    ctrl = z3.And(i["csr_we"] == 1, i["csr_addr"] == 0)
    order = z3.Or(i["g_start"] == 1, z3.And(ctrl, z3.Or(z3.Extract(1, 1, i["csr_wdata"]) == 1,
                                                       z3.And(z3.Extract(0, 0, i["csr_wdata"]) == 1, s["run"] == 0))))
    resync = z3.And(z3.Extract(15, 13, i["instr"]) == OP_WAIT, z3.Extract(6, 6, i["instr"]) == 1)
    recover = z3.Extract(11, 11, s["cfg_code"]) == 1
    runs = [i["rst"] == 0, s["run"] == 1, z3.Not(order), z3.Not(resync), z3.Not(recover), s["div_cnt"] != 0]
    fits = [] if whole else [z3.Or(s["cfg_div_int"] != 0xFFFF, s["cfg_div_frac"] == 0)]
    tick = s["div_cnt"] == 1
    fresh = z3.And(n["div_cnt"] == 1, frac(n) == 0)
    return {
        "every clock": (left(n) == left(s) - 256 + z3.If(tick, step, 0), runs + fits),
        "never stands at zero": (n["div_cnt"] != 0, runs + fits),
        "a start begins at zero": (z3.And(fresh, n["run"] == 1), [i["rst"] == 0, order]),
        "a stopped engine waits at zero": (fresh, [z3.Or(i["rst"] == 1, s["run"] == 0)]),
    }


def noticed_by(r, **k):
    """The claims that fail."""
    out = []
    for name, (claim, assume) in claims(r, **k).items():
        try:
            valid(claim, assume)
        except Counterexample:
            out.append(name)
    return out
