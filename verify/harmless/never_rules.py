"""What `never/` (a new wire format for every message) may do, whatever comes over the wires, whatever the keys are and whatever the host says"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import z3  # noqa: E402
from walk import Rules, Walk  # noqa: E402  (first: it sets the paths)
from phone_rules import YES, returns, within  # noqa: E402
from never import never as N  # noqa: E402

R, KEYS, STORE, BODIES = N.R, N.KEYS, 0x4000, 0x4040
WAYS = "begin next listen camp ready lead mark hear heard spent new air".split()


def rules(words, at):
    L7, TAG = at["L7"], at["TAG"]
    TAKE, SEND, table = at["TAKE"], at["SEND"], [words[a] for a in range(at["WIRES"], at["WIRES"] + 9)]
    end = SEND + 4                                          # of the data: variables, keys, tables

    def back(v, *names):
        return z3.Or(*(v == a for n in names for a in returns(words, at, n)))

    def speck(s):
        """In the cipher, called for a block, or for a tag by the one who opens or seals"""
        opening = [a for a in returns(words, at, "tagged") if at["open"] < a < at["bad"]]
        sealing = [a for a in returns(words, at, "tagged") if at["seal"] < a < at["load"]]
        assert len(opening) == 2 and len(sealing) == 1
        r7, way = s.reg(7), s.at(L7)
        return z3.And(z3.ULT(s.reg(3), 44), z3.Or(z3.And(back(r7, "block", "block3"), back(way, "ahead")), z3.And(z3.Or(*(r7 == a for a in opening)), back(way, "open")),
                                                  z3.And(r7 == sealing[0], back(way, "seal"))))

    def program(v):
        """One of the eight endings of a program"""
        return z3.Or(*(v == BODIES + N.BODY * n for n in range(8)))

    def copy(s):
        """Into the store of engine 0 or 1: 7 or 4 words of the beginning, then 6 of the ending, 32 fit"""
        to, first, last = s.reg(1) & 31, returns(words, at, "copy")[0], returns(words, at, "copy")[1]
        begin = z3.If(s.reg(6) == 0, z3.BitVecVal(7, 16), z3.BitVecVal(4, 16))
        text = z3.If(s.reg(6) == 0, z3.BitVecVal(TAKE, 16), z3.BitVecVal(SEND, 16))
        return z3.And(z3.Or(s.reg(6) == 0, s.reg(6) == 0x88), within(s.reg(1), STORE, STORE + 64), back(s.at(L7), "load"), program(s.at(TAG)), z3.UGE(s.reg(2), 1),
                      z3.Or(z3.And(s.reg(7) == first, z3.ULT(to, begin), s.reg(2) == begin - to, s.reg(3) == text + to),
                            z3.And(s.reg(7) == last, z3.UGE(to, begin), z3.ULT(to, begin + N.BODY), s.reg(2) == begin + N.BODY - to, s.reg(3) == s.at(TAG) + to - begin)))

    def stores(a, value, loads):
        """A variable, but not who we are nor the keys; or the programs of engines 0 and 1"""
        return z3.Or(z3.And(within(a, N.VARS, KEYS), a != at["SLAVE"], a != at["FIXED"]), within(a, STORE, STORE + 64))

    def loads(a, value, before, head):
        return z3.And(*(z3.Implies(a == at["WIRES"] + i, value == w) for i, w in enumerate(table)))

    def writes(a, v):
        """The settings of engines 0 and 1, and which engine has the three wires"""
        n = a & 0x1F
        return z3.Or(z3.And(within(a, 0x8000, 0x8040), z3.Or(*(n == k for k in (R.E_DIV_INT, R.E_SHIFT, 7, 8, 9, 10, R.E_PC)))), within(a, 0x8082, 0x8085),
                     a == 0x8000 + R.eng(0, R.E_FLAGS) % 256, a == 0x8000 + R.eng(3, R.E_FLAGS) % 256)

    def reads(a):
        return z3.Or(within(a, BODIES, BODIES + 64), a == at["EARS"], a == at["QUIET"])

    heads = dict({n: lambda s: YES for n in WAYS if n not in ("begin", "ready")}, speck=speck, copy=copy, ready=lambda s: z3.Or(s.reg(6) == 0, s.reg(6) == 0x88),
                 irq=lambda s: z3.And(back(s.reg(7), "irq"), z3.Or(s.reg(3) == at["EARS"], s.reg(3) == at["QUIET"])), bad=lambda s: back(s.at(L7), "open"))
    low = {at[n]: None for n in ("FLAGS", "TX", "TXB", "TIMER", "BOX", "PINS", "PINS1", "PINS2")}
    return Rules(heads=heads, stores=stores, loads=loads, track=(L7, TAG), data=range(N.VARS, end), sleeps=True, far=(writes, reads),
                 ports=low | {at["GCTRL"]: lambda v: z3.ULT(v, 0x100)}, reads={at[n]: None for n in ("STATUS", "RX", "TIMER", "BOX", "BOXES")})


def walk(code=None):
    labels = {}
    words, _, _, size = N.image([1, 2, 3, 4], [5, 6, 7, 8], False, 0, places=labels)            # (the keys are in the data, so for the walk they are any)
    e0, e1, e3 = (R.eng(e, 0) & 0xFF for e in (0, 1, 3))
    at = dict(labels, STATUS=e0 + R.E_STATUS, FLAGS=e0 + R.E_FLAGS, RX=e0 + R.E_RXFIFO, TX=e0 + R.E_TXFIFO, TXB=e1 + R.E_TXFIFO, GCTRL=0x80, PINS=0x82, PINS1=0x83,
              PINS2=0x84, TIMER=0xB8, BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, QUIET=0x8000 + e3 + R.E_STATUS, EARS=0x8000 + e0 + R.E_STATUS)
    return Walk(code or words[:size], {k: v for k, v in labels.items() if k.islower() and v < size}, rules(words[:size], at))


if __name__ == "__main__":
    import time
    t, w = time.time(), walk()
    e = w.all()
    print(len(w.instructions), "of", len(set(range(len(w.code))) - set(w.rules.data)), "instructions,", sum(n for _, n in e.values()), "paths,", round(time.time() - t, 1), "s")
