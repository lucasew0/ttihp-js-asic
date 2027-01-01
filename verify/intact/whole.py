"""Proof in one claim: on every clock, whatever comes in, the queue becomes exactly what a queue becomes.

intact.py goes case by case and names the cases. Four kinds of clock had no name: nothing asked for, push and pop together while
empty, the same while full, and a reset (or `clear`) with a push. Here nothing is named. The queue is a list of cnt words, the head first:

    after = [] on a reset, else  before[1 if popped:] + [wdata] if pushed
    popped: pop, and there was a word.  pushed: push, and there were fewer than four words (a pop on the same clock makes no room)

The claim holds for one clock from any state with at most four words, and the state after it has at most four. So it holds for ever."""

import os

import z3

from lib.prove import Counterexample, valid
from lib.rtl import Rtl

SRC = os.environ.get("VERIFY_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
FILE = "braavos_fifo.v"


def load(src=None):
    return Rtl([os.path.join(src or SRC, FILE)], "braavos_fifo")


def claims(r):
    """name -> (claim, assumptions)"""
    s, n, i, o = r.state, r.next, r.inputs, r.outputs

    def words(x):
        """the four places, counted from the head; only the first cnt are in the queue"""
        place = lambda k: z3.Extract(1, 0, x["rp"]) + k
        return [z3.If(place(k) == 0, x["mem0"], z3.If(place(k) == 1, x["mem1"], z3.If(place(k) == 2, x["mem2"], x["mem3"]))) for k in range(4)]

    cnt, before, after = s["cnt"], words(s), words(n)
    emptied = i["rst"] == 1 if "clear" not in i else z3.Or(i["rst"] == 1, i["clear"] == 1)       # a later chip has both
    popped, pushed = z3.And(i["pop"] == 1, cnt != 0), z3.And(i["push"] == 1, z3.ULT(cnt, 4))
    left = z3.If(popped, cnt - 1, cnt)
    right = []
    for k in range(4):
        old = z3.If(popped, before[k + 1] if k < 3 else before[3], before[k])
        right.append(z3.Implies(z3.ULT(k, n["cnt"]), after[k] == z3.If(z3.ULT(k, left), old, i["wdata"])))
    legal = [z3.ULE(cnt, 4)]
    return {
        "how many words": (n["cnt"] == z3.If(emptied, 0, z3.If(pushed, left + 1, left)), legal),
        "which words": (z3.And(right), legal),
        "never more than four": (z3.ULE(n["cnt"], 4), legal),
        "what the outputs say": (z3.And((o["empty"] == 1) == (cnt == 0), (o["full"] == 1) == (cnt == 4), o["level"] == cnt, o["rdata"] == before[0]), legal),
    }


def noticed_by(r):
    """The claims that fail."""
    out = []
    for name, (claim, assume) in claims(r).items():
        try:
            valid(claim, assume)
        except Counterexample:
            out.append(name)
    return out
