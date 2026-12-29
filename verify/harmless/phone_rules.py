"""What `phone/` (what is typed on a phone, the chip says to a device) may do, whatever the microphone hears"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "phone")]

import z3  # noqa: E402
from walk import Rules, Walk  # noqa: E402  (first, `kin/` has another one)
from answer import SPEEDS, R, image  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402

YES = z3.BoolVal(True)


def within(v, low, end):
    return z3.And(z3.UGE(v, low), z3.ULT(v, end))


def returns(words, labels, name):
    """The places behind the calls of `name`"""
    return [a + 1 for a, w in enumerate(words) if w >> 12 == 9 and w & 511 == labels[name]]


def rules(words, at):
    TIME, PLACE, ACC, ACC_END, TONES, BYTES, BYTES_END, SIGNS, SIGNS_END, TEXT_END, WORDS_END = (at[n] for n in (
        "TIME PLACE ACC ACC_END TONES BYTES BYTES_END SIGNS SIGNS_END TEXT_END WORDS_END").split())
    size, ecc, end = BYTES_END - BYTES, SIGNS_END - SIGNS + 1, TONES + 6 * (BYTES_END - BYTES) - 2
    first, second = returns(words, at, "fit")
    emptied, (known, onward) = returns(words, at, "empty"), returns(words, at, "mul")

    def tone(s):
        p = s.at(PLACE)
        return z3.And(within(p, ACC, ACC_END), (p - ACC) & 1 == 0)

    def look(s):
        p = s.at(PLACE)
        return z3.And(within(p, ACC, ACC_END), z3.Or(z3.And(s.reg(7) == first, (p - ACC) & 1 == 0), z3.And(s.reg(7) == second, (p - ACC) & 1 == 1)))

    def pair(s):
        k = size - s.reg(5)
        return z3.And(within(s.reg(5), 1, size + 1), s.reg(4) == BYTES + k, s.reg(3) == TONES + 6 * k)

    def place(s):
        return within(s.reg(6), BYTES, BYTES_END + 1)

    def times(s):
        return z3.And(within(s.reg(6), BYTES, BYTES_END), within(s.reg(5), SIGNS, SIGNS_END))

    def bits(s):
        return z3.And(within(s.reg(6), BYTES, BYTES_END), z3.Or(z3.And(s.reg(7) == known, within(s.reg(5), SIGNS, SIGNS_END)), s.reg(7) == onward))

    def root(s):
        return z3.ULT(s.reg(5), ecc)

    def digit(s):
        k = s.reg(3) - BYTES
        return z3.And(within(s.reg(3), BYTES, TEXT_END), s.reg(5) == TONES + z3.LShR(k, 2))

    heads = dict(wait=lambda s: YES, tone=tone, look=look, best=lambda s: z3.And(within(s.reg(3), ACC, ACC_END), (s.reg(3) - ACC) & 1 == 0),
                 move=lambda s: z3.And(within(s.reg(2), 1, end - TONES), s.reg(3) == end - 1 - s.reg(2)), pair=pair, root=root,
                 next=lambda s: z3.And(root(s), within(s.reg(3), BYTES, BYTES_END)), twice=lambda s: z3.And(root(s), within(s.reg(3), BYTES, BYTES_END)),
                 place=place, times=times, bits=bits, hex=lambda s: within(s.reg(3), BYTES, TEXT_END),
                 say=lambda s: z3.And(digit(s), (s.reg(3) - BYTES) & 3 == 0), digit=digit, push=lambda s: within(s.reg(3), TONES, WORDS_END),
                 forget=lambda s: z3.And(within(s.reg(2), 1, end - TONES + 1), s.reg(3) == end - s.reg(2)),
                 clear=lambda s: z3.And(within(s.reg(3), ACC, ACC_END), z3.Or(*(s.reg(7) == a for a in emptied))))
    return Rules(heads=heads, stores=lambda a, value, loads: within(a, TIME, end), track=(PLACE,), data=range(TIME, end),
                 ports={at["CTRL1"]: lambda v: z3.ULT(v, 2), at["TX1"]: None}, reads={at[n]: None for n in ("STATUS0", "RX0", "STATUS1")})


def programs(image, kinds, shortest, seed="proof", many=300):
    """The byte-engine's program depends on the protocol only by its length and by whether the listener has to be started again: one lesson for each"""
    found = {}
    for i in (i for i in range(many) if i % 16 in kinds):
        lesson = Lesson(Protocol(seed, i, shortest))
        for speed in SPEEDS:
            found.setdefault(tuple(image(lesson, speed)[0]), (lesson, speed))
    return found


def walk(lesson=None, speed="normal", code=None):
    words, _, at = image(lesson or Lesson(Protocol("proof", 8, (300, 1000))), speed)
    one = R.eng(1, 0) & 0xFF
    at |= dict(STATUS0=R.E_STATUS, RX0=R.E_RXFIFO, CTRL1=one, STATUS1=one + R.E_STATUS, TX1=one + R.E_TXFIFO)
    return Walk(code or words, {k: v for k, v in at.items() if k.islower() and v < len(words)}, rules(words, at))


if __name__ == "__main__":
    for n, job in programs(image, range(8, 15), (60, 1000)).items():
        w = walk(*job)
        ways = w.all()
        assert w.instructions == set(range(len(n))) - set(w.rules.data)
        print(len(n), "words,", job[1], len(w.instructions), "of the program,", sum(p for _, p in ways.values()), "paths")
