"""Whatever comes over the wire, signed or not: the program writes over neither itself nor the key (see ../harmless/lesson_rules.py)"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "harmless")]

import z3  # noqa: E402
import lesson_rules as L  # noqa: E402
from walk import Walk  # noqa: E402
from signed import CHIP_KEY, HEAD, KEYS, image  # noqa: E402


def walk(code=None):
    words, at, _ = image(CHIP_KEY)
    buf, stop = at["BUF"], at["STOP"]
    rules = L.rules(at, sign=2)
    known, lesson = rules.stores, rules.heads["top"]

    def signing(s, ahead=0):
        """The end of what is signed lies in the lesson, and the next two words begin before it"""
        end = s.at(stop)
        n = s.at(buf) & 0xFF
        return z3.And(lesson(s), z3.ULE(1, n), z3.ULE(n, L.LONGEST), z3.UGT(end, buf), z3.ULE(end, buf + HEAD + L.LONGEST), z3.UGE(s.reg(6), buf), z3.ULT(s.reg(6), end + ahead))

    rules.stores = lambda a, v, loads: z3.And(z3.Or(known(a, v, loads), *(a == at[n] for n in ("DEAF", "STOP", "SIGN", "SIGN2"))))
    rules.heads |= dict(two_=signing, speck=lambda s: z3.And(signing(s, 2), z3.ULT(s.reg(3), 22)))
    rules.track += (stop,)
    rules.data = range(1, KEYS + 22)
    return Walk(code or words, L.at_labels(at, len(words)), rules)


if __name__ == "__main__":
    w = walk()
    w.all()
    print(len(w.instructions), "of", len(w.code) - len(w.rules.data), "instructions")
