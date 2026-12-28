"""What `crowd/` (a whole bus of I2C devices in one program) may do, whatever happens on the bus and whichever devices it plays"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import z3  # noqa: E402
from walk import Rules, Walk  # noqa: E402  (first: it sets the paths)
from words import words  # noqa: E402
from crowd import crowd as C  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

R, TABLE = C.R, C.DEVICES
# Any device at all: its place in the table, its first register, its size - 1
WHO, FIRST, SIZE = (z3.BitVec(n, 16) for n in ("who", "first", "size"))
ANY = z3.And(z3.UGE(WHO, TABLE), z3.ULT(WHO, TABLE + 128), z3.Or(*(SIZE == n - 1 for n in (1, 2, 4, 8, 16, 32))), FIRST & SIZE == 0,
             z3.UGE(FIRST, C.REGISTERS), z3.ULE(FIRST + SIZE, 511))


def belongs(word):
    """A word of the table that points into the registers of this device"""
    return z3.And(z3.LShR(word, 9) == SIZE, word & 511 & ~SIZE == FIRST)


def heard(found):
    """The words of the listener as ranges"""
    ends = sorted(found)
    ranges = [[ends[0], ends[0]]]
    for w in ends[1:]:
        if w == ranges[-1][1] + 1:
            ranges[-1][1] = w
        else:
            ranges.append([w, w])
    return lambda v: z3.Or(*(z3.And(z3.UGE(v, a), z3.ULE(v, b)) for a, b in ranges)), ranges


def before():
    """The listener as it was before this proof: it took the three ones in front of an address from the clock"""
    return C.LISTEN.format(last=6, direction=C.DIRECTION).replace("in l3 ", "in l0 ").replace("in l3\n", "in l0\n")


def listener(text=None):
    """Every word that the listening engine can hand over, for any levels of the two wires at any clock"""
    text = text or C.LISTEN.format(last=6, direction=C.DIRECTION)
    levels = [scl | sda << 1 | sda << 2 for scl in (0, 1) for sda in (0, 1)]
    return words(assemble(text), levels, shift=C.SHIFT, lane=C.LANES)


def rules(found):
    def playing(s):
        """r1 is the device's word in the table, r3 what belongs in there"""
        return z3.And(ANY, s.reg(1) == WHO, belongs(s.reg(3)))

    def table(a):
        return z3.And(z3.UGE(a, TABLE), z3.ULT(a, TABLE + 128))

    def loads(a, value, before, head):
        """An address without a device has a 0. With one, it is the device that we speak of from here on, so this may be said only once"""
        if head in ("read", "more"):
            return z3.BoolVal(True)
        return z3.Implies(z3.And(table(a), *(z3.Not(table(b)) for b, _ in before)), z3.Or(value == 0, z3.And(ANY, a == WHO, belongs(value))))

    def stores(a, value, before):
        """Its own pointer, inside its registers; or one of its registers, of which only the bits change that may be written"""
        same = [z3.And(a == b, (value ^ v) & ~z3.LShR(v, 8) & 0xFFFF == 0) for b, v in before]
        return z3.Or(z3.And(a == WHO, belongs(value)), z3.And(belongs(a), z3.Or(*same)))

    voice, take = R.eng(C.VOICE, 0) & 0xFF, assemble(C.ANSWER).labels["take"]
    return Rules(heads=dict(idle=lambda s: z3.BoolVal(True), read=playing, more=lambda s: z3.And(playing(s), s.reg(5) == 3)), stores=stores, loads=loads, sleeps=True,
                 ports={voice: lambda v: v == 3, voice + R.E_START: lambda v: z3.Or(v == 0, v == take), voice + R.E_TXFIFO: None},
                 reads={(R.eng(C.EARS, 0) & 0xFF) + R.E_RXFIFO: heard(found)[0]}, data=range(0))


def walk(found=None, code=None):
    words_, labels = C.program()
    return Walk(code or words_, labels, rules(found or listener()[0]))


if __name__ == "__main__":
    found, states = listener()
    print("the listener can be in", states, "states and hands over", " and ".join(f"{a:#x} to {b:#x}" for a, b in heard(found)[1]))
    w = walk(found)
    for (a, b), (clocks, paths) in w.all().items():
        print(f"{a or 'start'} -> {b}: {paths} paths, at most {clocks} clocks")
    print(len(w.instructions), "places of the program reached,", len(w.code), "words")
