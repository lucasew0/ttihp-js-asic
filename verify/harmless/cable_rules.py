"""What `cable/` (two chips on any wires) may do, whatever the wires, the other end and the host do"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import z3  # noqa: E402
from walk import Rules, Walk  # noqa: E402  (first: it sets the paths)
from phone_rules import returns, within  # noqa: E402
from cable import cable as C  # noqa: E402

R, FIELD = C.R, {n: i for i, n in enumerate(C.FIELDS)}
ENGINE = {n: getattr(R, "E_" + n) for n in "CTRL START DIV_INT LANECFG STATUS TXFIFO RXFIFO PC".split()}
PLAIN = "each".split()
WIRE = "hear busy done late dead again retry lost take taken asks fine top keep say send pick empty head leave asker good adv".split()


def rules(words, at):
    WIRES, TXS, RXS, L1, H = (at[n] for n in ("WIRES", "TXS", "RXS", "L1", "H"))
    fixed = [at[n] for n in ("MINE", "THEIRS", "ROLE")]
    served = at["served"]

    def one(v):
        """The first word of a wire"""
        return z3.And(within(v, WIRES, WIRES + 32), (v - WIRES) & 7 == 0)

    def linked(s):
        return s.at(L1) == served

    def wire(s):
        """r6 is a wire, r5 its engine, and serve will find its way back"""
        return z3.And(one(s.reg(6)), s.reg(5) == 0x8000 + 4 * (s.reg(6) - WIRES), linked(s))

    def slot(v):
        return z3.Or(v == 0, within(v, TXS, TXS + 8))

    def field(a, name):
        return z3.And(within(a, WIRES, WIRES + 32), (a - WIRES) & 7 == FIELD[name])

    def stores(a, value, loads):
        """A variable; a message; a wire's word, but never where its engine is, and its message can only be one of the eight"""
        own = z3.And(within(a, 1, WIRES), *(a != f for f in fixed))
        return z3.And(z3.Or(z3.And(own, z3.Implies(a == L1, value == served)), within(a, TXS, RXS + 24),
                            z3.And(within(a, WIRES, WIRES + 32), z3.Not(field(a, "BASE")), z3.Implies(field(a, "SLOT"), slot(value)))))

    def loads(a, value, before, head):
        return z3.And(z3.Implies(field(a, "BASE"), value == 0x8000 + 4 * (a - FIELD["BASE"] - WIRES)), z3.Implies(field(a, "SLOT"), slot(value)))

    def engine(a, names):
        """One of these registers of one of the four engines"""
        return z3.And(within(a, 0x8000, 0x8080), z3.Or(*(a & 31 == ENGINE[n] for n in names)))

    def back(s, name):
        return z3.Or(*(s.reg(7) == a for a in returns(words, at, name)))

    def free(s):
        k = s.reg(4) - 0x8000
        return z3.And(wire(s), back(s, "free"), z3.ULT(k, 128), k & 31 == 0, s.reg(2) == 1 << z3.LShR(k, 5))

    heads = dict({n: wire for n in WIRE}, each=lambda s: one(s.reg(6)), free1=free,
                 wash=lambda s: z3.And(wire(s), z3.Or(back(s, "wash"), back(s, "listen"))),
                 crc1=lambda s: z3.And(wire(s), back(s, "crc"), within(s.reg(2), 1, 4), s.reg(4) == H + 3 - s.reg(2)),
                 twin=lambda s: z3.And(wire(s), one(s.reg(4))))
    near = {at[n]: None for n in ("CRCVAL", "FEED", "BOX")}
    return Rules(heads=heads, stores=stores, loads=loads, track=(L1,), data=range(1, RXS + 24), ports=near,
                 reads={at[n]: None for n in ("TIMER", "GCTRL", "BOX", "BOXES", "CRCVAL")},
                 far=(lambda a, v: engine(a, ("CTRL", "START", "DIV_INT", "LANECFG", "TXFIFO")), lambda a: engine(a, ("CTRL", "DIV_INT", "LANECFG", "STATUS", "RXFIFO", "PC"))))


def walk(code=None, change=()):
    words, _, at, used = C.image(0, change=change)
    at = dict(at, TIMER=0xB8, GCTRL=0x80, BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, CRCVAL=0x95, FEED=0x97)
    return Walk(code or words[:used], {k: v for k, v in at.items() if k.islower() and v < used}, rules(words[:used], at))


if __name__ == "__main__":
    import time
    t, w = time.time(), walk()
    e = w.all()
    print(len(w.instructions), "of", len(set(range(len(w.code))) - set(w.rules.data)), "instructions,", sum(n for _, n in e.values()), "paths,", round(time.time() - t, 1), "s")
