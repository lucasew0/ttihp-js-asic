"""What `sing/` (the chip tells a phone what it has heard) may do, whatever the device says and whenever"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "sing")]

import z3  # noqa: E402
from walk import Rules, Walk  # noqa: E402  (first, `kin/` has another one)
from phone_rules import YES, programs, returns, within  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402
from sing import WORDS, R, ecc, image  # noqa: E402

LONGEST = 4 * WORDS


def table(length):
    """Bytes of redundancy for a length"""
    t = z3.BitVecVal(ecc(LONGEST), 16)
    for n in range(1, WORDS):
        t = z3.If(length == 4 * n, z3.BitVecVal(ecc(4 * n), 16), t)
    return t


def rules(words, at, count):
    LEFT = at["LEFT"]
    TAIL, FROM, N, CHUNKS, COUNT, LEN, ECC, AT, END, LINK = (at[n] for n in "TAIL FROM N CHUNKS COUNT LEN ECC AT END LINK".split())
    TEXT, MSG, REST, GEN, PHASE, PACE, ECCS, RING = (at[n] for n in "TEXT MSG REST GEN PHASE PACE ECCS RING".split())
    end = PACE + 16
    m_term, m_root, m_over = returns(words, at, "mul")
    marked = returns(words, at, "mark")

    def left(s):
        return s.at(AT) - s.at(TAIL)

    def digits(s):
        t = s.reg(5) - TEXT
        return z3.And(z3.ULE(left(s), WORDS), z3.ULE(t, LONGEST), t & 3 == 0, z3.ULE(t + 4 * left(s), LONGEST), z3.UGE(t + left(s), 1))

    def digit(s):
        t, r4 = s.reg(5) - TEXT, s.reg(4)
        return z3.And(within(r4, 1, 5), z3.ULE(left(s), WORDS), z3.ULE(t, LONGEST), (t + r4) & 3 == 0, z3.ULE(t + r4 + 4 * left(s), LONGEST))

    def coded(s):
        """There is a text: 4, 8, ... bytes, and its redundancy is what the table says"""
        n = s.at(LEN)
        return z3.And(within(n, 4, LONGEST + 1), n & 3 == 0, s.at(END) == TEXT + n, s.at(ECC) == table(n))

    def root(s):
        return z3.And(coded(s), z3.ULT(s.at(COUNT), s.at(ECC)))

    def term(s):
        return z3.And(root(s), z3.UGE(s.reg(5), GEN), z3.ULE(s.reg(5), GEN + s.at(COUNT)))

    def over(s):
        k = s.at(ECC) - s.at(COUNT)
        return z3.And(coded(s), within(s.at(FROM), TEXT, s.at(END)), within(s.at(COUNT), 1, s.at(ECC) + 1), s.reg(5) == REST + k)

    def song(s, taken=0):
        """What is left of the bytes lies in MSG; or the end mark is being played, and then CHUNKS is -1"""
        c, f = s.at(CHUNKS), s.at(FROM)
        return z3.Or(c == 0xFFFF, z3.And(z3.ULE(c, 17), within(f, MSG, MSG + 51), z3.ULE(3 * (c + taken) + f - MSG, 50)))

    def third(s):
        return z3.And(coded(s), s.reg(2) == 3, z3.ULE(s.reg(4), 17), within(s.reg(5), 3, LONGEST + 20), 3 * s.reg(4) + s.reg(5) == s.at(LEN) + s.at(ECC) + 5)

    def bits(s):
        return z3.Or(z3.And(s.reg(7) == m_term, term(s)), z3.And(s.reg(7) == m_root, root(s)), z3.And(s.reg(7) == m_over, over(s)))

    def sample(s):
        return z3.And(song(s), z3.Or(s.at(N) == 6, s.at(N) == 16))

    def three(s):
        half = z3.LShR(s.reg(5), 1)
        return z3.And(song(s, 1), s.at(CHUNKS) != 0xFFFF, z3.Or(*(s.reg(5) == k for k in (0, 2, 4))), s.reg(4) == s.at(FROM) + half)

    heads = dict(
        idle=lambda s: YES, digits=digits, digit=digit, term=term, root=root, bits=bits, over=over, third=third, sample=sample, three=three,
        clear=lambda s: z3.And(coded(s), within(s.reg(2), 1, 14), s.reg(5) == GEN + 13 - s.reg(2), s.reg(3) == REST + 13 - s.reg(2)),
        byte=lambda s: z3.And(coded(s), within(s.reg(5), TEXT, s.at(END))),
        tail=lambda s: z3.And(coded(s), within(s.reg(2), 1, s.at(ECC) + 1), s.reg(5) == s.at(END) + s.at(ECC) - s.reg(2), s.reg(3) == REST + s.at(ECC) - s.reg(2)),
        tone=lambda s: z3.And(sample(s), within(s.reg(4), 1, s.at(N) + 1), s.reg(3) == PHASE + s.at(N) - s.reg(4), s.reg(6) == at["SINE"]),
        put=lambda s: z3.And(sample(s), within(s.reg(4), 1, 5)),
        marks=lambda s: z3.And(song(s), z3.ULT(s.reg(5), 16), z3.Or(*(s.at(LINK) == a for a in marked))))

    def counted(f):
        """And of the message that is on its way 1 to `count` words are still to come: that ends the loop that takes them"""
        return lambda s: z3.And(f(s), within(s.at(LEFT), 1, count + 1))
    heads = {n: counted(f) for n, f in heads.items()}

    def stores(a, value, loads):
        """Everywhere but in the two tables of constants"""
        return z3.And(within(a, 1, end), z3.Not(within(a, ECCS, MSG)))

    def loads(a, value, before, head):
        return z3.Implies(within(a, ECCS, ECCS + WORDS), value == table(4 * (a - ECCS + 1)))

    return Rules(heads=heads, stores=stores, loads=loads, track=(at["HEAD"], LEFT, TAIL, FROM, N, CHUNKS, COUNT, LEN, ECC, AT, END, LINK), data=range(1, end),
                 ports={at["TX0"]: None, at["CTRL1"]: lambda v: z3.ULT(v, 3)}, reads={at[n]: None for n in ("STATUS0", "STATUS1", "RX1", "BITS1", "LANES2")})


def walk(lesson=None, speed="normal", code=None):
    """Without a lesson: a fast listener, which has to be started again after every message. That is the longest program"""
    lesson = lesson or Lesson(Protocol("proof", 3, (60, 60)))
    words, _, at = image(lesson, speed)
    one = R.eng(1, 0) & 0xFF
    at |= dict(STATUS0=R.E_STATUS, TX0=R.E_TXFIFO, CTRL1=one, STATUS1=one + R.E_STATUS, RX1=one + R.E_RXFIFO, BITS1=one + 0x18, LANES2=one + 0x39)
    return Walk(code or words, {k: v for k, v in at.items() if k.islower() and v < len(words)}, rules(words, at, lesson.p.count))


if __name__ == "__main__":
    for n, job in programs(image, range(7), (60, 1000)).items():
        w = walk(*job)
        ways = w.all()
        assert w.instructions == set(range(len(n))) - set(w.rules.data)
        print(len(n), "words,", job[1], len(w.instructions), "of the program,", sum(p for _, p in ways.values()), "paths")
