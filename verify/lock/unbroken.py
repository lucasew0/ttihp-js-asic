"""The stronger lock too writes over neither itself nor the key, whatever comes over the wire (see ../harmless/ and ../signed/unbroken.py)"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "harmless")]

import z3  # noqa: E402
import lesson_rules as L  # noqa: E402
from walk import Walk  # noqa: E402
from lock import KEYS, VEIL, image  # noqa: E402
from signed import CHIP_KEY, HEAD  # noqa: E402


def walk(code=None):
    words, at, _ = image(CHIP_KEY)
    buf, stop = at["BUF"], at["STOP"]
    rules = L.rules(at, sign=2, veil=VEIL)
    known = rules.stores

    def fits(n):
        return z3.And(z3.ULE(1, n & 0xFF), z3.ULE(n & 0xFF, L.LONGEST))

    def ends(s):
        return z3.And(z3.UGT(s.at(stop), buf), z3.ULE(s.at(stop), buf + HEAD + L.LONGEST))

    def whole(s):
        return z3.UGE(s.at(at["COUNT"]), 0x8000)          # nothing more is taken in

    def signing(s, ahead=0):
        return z3.And(whole(s), fits(s.at(buf) ^ s.at(VEIL)), ends(s), z3.UGE(s.reg(6), buf), z3.ULT(s.reg(6), s.at(stop) + ahead))

    def bare(s):
        """Up to r3 the lesson lies there without its veil, if what is in r5 is the right one"""
        first, right = s.at(buf), s.at(at["OPEN"]) == s.at(VEIL)
        return z3.And(whole(s), ends(s), s.reg(5) == s.at(at["OPEN"]), z3.UGE(s.reg(3), buf), z3.ULE(s.reg(3), s.at(stop)),
                      z3.If(s.reg(3) == buf, fits(first ^ s.at(VEIL)), z3.Implies(right, fits(first))))

    rules.stores = lambda a, v, loads: z3.And(z3.Or(known(a, v, loads), *(a == at[n] for n in ("DEAF", "STOP", "SIGN", "SIGN2", "OPEN"))))
    rules.heads |= dict(two_=signing, speck=lambda s: z3.And(signing(s, 2), z3.ULT(s.reg(3), 22)), bare=bare)
    rules.track += (stop, VEIL, at["OPEN"])
    rules.data = range(1, KEYS + 22)
    return Walk(code or words, L.at_labels(at, len(words)), rules)


if __name__ == "__main__":
    w = walk()
    w.all()
    print(len(w.instructions), "of", len(w.code) - len(w.rules.data), "instructions")
