"""On the Verilog.

  python3 accident.py devices SEED 0 40            the stronger lock with made-up devices, as in ../signed/maker.py
  python3 accident.py forge SEED 0 40              forged lessons without an accident, as there
  python3 accident.py flips old|new SEED 0 40      a stranger comes after one bit of the program has turned over, and speaks if his lesson was taken"""

import random
import sys
from collections import Counter

import glitch as G  # isort: skip  (first: it sets the paths)
import lock
import signed
from made_up import Protocol
from maker import Signed, devices, forge
from lesson import Lesson, seal
from plug import R, talk

NOTHING = 0x8000                        # a branch to the next instruction


def stranger(by, word, value, p, r):
    """What a device without the key gets, if `word` of the program is `value`: refused, taken (and does its message work?)"""
    b = Signed(by=by)
    b.write(R.SRAM_BASE + word, [value])
    lesson = Lesson(p)
    b.allowed = 0xE
    before = b.learned()
    b.raw(seal(lesson.words[:-2] + [r.getrandbits(16), r.getrandbits(16)]), p.rest)
    if b.learned() == before:
        return "refused"
    b.heard()
    return "taken, and it speaks" if talk(b, p, lesson, r) is None else "rubbish"


def plain(seed, i):
    while True:
        try:
            p = Protocol(f"{seed}/lock", i, (100, 4000))
            Lesson(p)
            return p
        except ValueError:
            i += 1000


def flips(which, seed, i):
    by, r = dict(old=signed, new=lock)[which], random.Random(f"{seed}/{i}/flips")
    code = by.image(signed.CHIP_KEY)[0]
    word, bit = r.randrange(len(code)), r.randrange(16)
    return Counter({stranger(by, word, code[word] ^ 1 << bit, plain(seed, i), r): 1})


def named(which, seed="named"):
    """Those that the quick model names: {(word, bit or None for an instruction left out): what happens}"""
    by, out = dict(old=signed, new=lock)[which], {}
    code, _, found, _ = G.study(which, seed, 0, quick=True)
    for word, bit in sorted({(x[4], x[5] if x[1] == "mem" else 99) for x in found if x[1] in ("mem", "skip")}):
        value = code[word] ^ 1 << bit if bit < 16 else NOTHING
        out[word, bit] = stranger(by, word, value, plain(seed, word), random.Random(word))
    return out


if __name__ == "__main__":
    what, *rest = sys.argv[1:]
    if what == "named":
        print(named(rest[0]))
    else:
        do = dict(devices=lambda s, i: devices(s, i, by=lock), forge=lambda s, i: forge(s, i, lock), flips=lambda s, i: flips(rest[0], s, i))[what]
        seed, a, z = rest[-3], int(rest[-2]), int(rest[-1])
        print(dict(sorted(sum((+do(seed, i) for i in range(a, z)), Counter()).items())))
