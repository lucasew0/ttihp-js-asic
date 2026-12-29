"""One accident in the chip while a stranger teaches it: does it take the forged lesson?  See lock.cpp.

  python3 glitch.py old|new SEED 0 4 [TWO]     lessons 0 to 3; TWO: pairs of instructions left out, chosen at random"""

import hashlib
import os
import random
import subprocess
import sys
import tempfile
from collections import Counter

import lock as K  # isort: skip  (first: it sets the paths)
import signed as S
from lesson import Lesson, seal
from made_up import Protocol

HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = ("mem", "skip", "word", "reg", "two")
WHAT = dict(mem="a bit of the memory turned over", skip="an instruction left out", word="a wrong bit in one instruction", reg="a wrong bit in a register",
            two="two instructions left out")


def program():
    source = os.path.join(HERE, "lock.cpp")
    out = os.path.join(tempfile.gettempdir(), "verify-lock-" + hashlib.sha256(open(source, "rb").read()).hexdigest()[:16])
    if not os.path.exists(out):
        subprocess.run(["g++", "-O3", "-std=c++17", "-o", f"{out}.{os.getpid()}", source], check=True)
        os.replace(f"{out}.{os.getpid()}", out)
    return out


def lessons(seed, i, sign):
    """One that is right, and what a stranger may try: any signature, zeros, the one that he has recorded, one after which the last word is 0"""
    r, found, k = random.Random(f"{seed}/{i}/lock"), [], 1000 * i
    while len(found) < 2:
        try:
            found.append(Lesson(Protocol(seed, k)).words)
        except ValueError:
            pass
        k += 1
    good, body = sign(S.CHIP_KEY, found[0]), found[1][:-2]
    zero = next(x for x in (seal(body + [r.getrandbits(16), r.getrandbits(16)]) for _ in range(10 ** 7)) if not x[-1])
    return good, [seal(body + s) for s in ([r.getrandbits(16), r.getrandbits(16)], [0, 0], good[-4:-2])] + [zero]


def run(code, good, forged, two=0, seed=1, quick=False):
    """[(what happened: o the forged program is in, g something else is; kind; lesson; when; where; which bit)], runs of each kind"""
    ask = [S.HEAD, two, seed, len(code), *code, len(good), *good, len(forged)] + [x for f in forged for x in [len(f), *f]]
    out = subprocess.run([program()] + ["quick"] * quick, input=" ".join(map(str, ask)), capture_output=True, text=True).stdout.splitlines()
    assert out and out[-1] == "end", out[-3:]
    runs = Counter()
    for x in out:
        if x.startswith("runs"):
            runs.update(dict(zip(KINDS, map(int, x.split()[2:]))))
    return [(a, b, *map(int, c)) for a, b, *c in (x.split() for x in out[:-1]) if a != "runs"], runs


def study(which, seed, i, two=0, quick=False):
    m = dict(old=S, new=K)[which]
    code, names, _ = m.image(S.CHIP_KEY)
    return (code, names, *run(code, *lessons(seed, i, m.sign), two, i + 1, quick))


if __name__ == "__main__":
    which, seed, a, z = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    two = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    total, seen, places = Counter(), Counter(), Counter()
    for i in range(a, z):
        code, names, found, runs = study(which, seed, i, two)
        where = sorted((v, k) for k, v in names.items() if isinstance(v, int) and k.islower() and v < len(code))
        total += runs
        for v, kind, _, _, pc, _ in found:
            seen[kind, v] += 1
            at, name = max((x for x in where if x[0] <= pc), default=(0, "start"))
            places[v, kind, pc, f"{name}+{pc - at}"] += 1
    for k, n in sorted(places.items()):
        if k[0] == "o" or "all" in sys.argv:
            print(*k, f"{code[k[2]]:04x}", n)
    for k in KINDS:
        print(f"{WHAT[k]}: {total[k]} times, open {seen[k, 'o']}, rubbish in the engine {seen[k, 'g']}")
