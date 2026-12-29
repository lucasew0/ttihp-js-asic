"""Whatever comes back from the wire: the program writes only its own four words, and never leaves its place (see ../harmless/walk.py)"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "harmless")]

import z3  # noqa: E402
from walk import Rules, Walk  # noqa: E402
from span import WORDS, R, image  # noqa: E402


def walk():
    code, labels = image()
    own = [labels[n] for n in ("SPAN", "LAST", "LEAST", "LEFT")]
    yes, zero = (lambda s: z3.BoolVal(True)), R.eng(0, 0) & 0xFF
    rules = Rules(heads=dict(main=yes, word=lambda s: z3.And(z3.UGE(s.reg(6), 1), z3.ULE(s.reg(6), WORDS)), first=lambda s: z3.And(z3.UGE(s.reg(6), 1), z3.ULE(s.reg(6), WORDS))),
                  stores=lambda a, value, loads: z3.Or(*(a == o for o in own)), ports={zero: lambda v: z3.ULT(v, 2), R.MBOX & 0xFF: None},
                  reads={zero + R.E_STATUS: None, zero + R.E_RXFIFO: None}, data=range(min(own), max(own) + 1))
    return Walk(code, {k: v for k, v in labels.items() if k.islower()}, rules)


if __name__ == "__main__":
    print(walk().all())
