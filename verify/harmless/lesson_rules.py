"""What `teach/` (a device that brings its own driver) may do, whatever comes over the wire"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "teach")]

import z3  # noqa: E402
from teach import HEAD, image  # noqa: E402
from walk import Rules, Walk  # noqa: E402

STORE = 0x4020                          # the program of engine 1
LONGEST = 32                            # words that it holds


def rules(at, sign=0, veil=None):
    """`sign`: words of a signature behind the program, see ../signed/. `veil`: the place of a word that lies over the lesson, see ../lock/"""
    count, end, buf = at["COUNT"], at["END"], at["BUF"]

    def lesson(s):
        """Either nothing is being taken in, or a lesson of a possible length, of which COUNT words are there"""
        n = (s.at(buf) ^ s.at(veil) if veil else s.at(buf)) & 0xFF
        return z3.Or(z3.UGE(s.at(count), 0x8000), s.at(count) == 0,
                     z3.And(z3.ULT(s.at(count), s.at(end)), s.at(end) == n + HEAD + 2 + sign, z3.ULE(1, n), z3.ULE(n, LONGEST)))

    def rest(s):
        return z3.And(lesson(s), s.reg(3) == STORE, s.reg(4) == buf, z3.ULE(1, s.reg(2)), z3.ULE(s.reg(2), LONGEST))

    def copy(s):
        k = s.reg(3) - STORE
        return z3.And(lesson(s), s.reg(4) == buf + k, z3.ULT(k, LONGEST), z3.ULE(1, s.reg(2)), z3.ULE(s.reg(2), LONGEST - k))

    def stores(a, value, loads):
        own = [a == at[n] for n in ("COUNT", "END", "TALK", "LEFT", "GOOD")]
        return z3.Or(*own, z3.And(z3.UGE(a, buf), z3.ULT(a, 512)), z3.And(z3.UGE(a, STORE), z3.ULT(a, STORE + LONGEST)))

    def pin(v):
        """Nobody drives this pin, or a lane of engine 1 does"""
        return z3.Or(v & 0x10 == 0, v & 0x1C == 0x14)

    def seen(v):
        """W0 to W3, or the lane that the engine keeps for itself"""
        return z3.And(*(z3.Or(z3.ULT(x, 4), x == 9) for x in (v & 31, z3.LShR(v, 8) & 31)))

    free = "FLAGS BOX CTRL1 START1 WRAP1 DIV1 FRAC1 SHIFT1 CODE1 LANES1 SIDE1 TX1 LEVELS1 KNOWN".split()
    ports = {at[n]: None for n in free} | {at[n]: pin for n in ("PIN1", "PIN2", "PIN3", "PINS")} | {at[n]: seen for n in ("IN1", "IN1B")}
    return Rules(heads=dict(top=lesson, stale=lesson, behind=lesson, rest=rest, copy=copy), stores=stores, ports=ports,
                 reads={at[n]: None for n in "STATUS RX STATUS1 RX1 BOX BOXES CRCLO CRCHI".split()}, track=(count, end, buf),
                 data=range(1, 6))


def walk(weak=False, code=None):
    words, at, _ = image(weak)
    return Walk(code or words, at_labels(at, len(words)), rules(at))


def at_labels(at, n):
    """Only the names that are places in the program"""
    return {k: v for k, v in at.items() if k.islower() and v < n}


if __name__ == "__main__":
    w = walk()
    for (a, b), (clocks, paths) in w.all().items():
        print(f"{a or 'start'} -> {b}: {paths} paths, at most {clocks} clocks")
    print(len(w.instructions), "places of the program reached,", len(w.code), "words")
