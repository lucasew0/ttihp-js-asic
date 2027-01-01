"""python shorter/shorter.py [--code-is-not-data] FILE.json...: is there a shorter way to do the same?

A word that the program may read as data stays as it is. Most programs read their memory at places that the analysis can't tell, and then nothing is changed; with --code-is-not-data the
author promises that these reads never meet an instruction (kin/, which hands on and adds up its own code, may not say so).

Takes every one to four instructions of a byte-engine program that only calculate, tries ALL ways to do it with fewer (nothing, one, two; three only from the registers and numbers at hand), and
proves the ones that are right for examples with a solver, for every value that the registers can have there. Massalin's superoptimizer (1987) did this for the 68000; `needless/` says which
values can come and what is needed behind. FILE: programs kept by `needless.collect`."""

import json
import os
import random
import subprocess
import sys
import tempfile

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

from needless.flow import Bits, M, of_text, tidy  # noqa: E402

CALCULATES = {0, 1, 2, 3, 12, 13, 14}
NOP = 0xF000
FEW = 700                                       # so many instructions at most for a search for three


def run(w, regs, flags, word=lambda x: x & M, pick=lambda c, a, b: a if c else b, shift=lambda a, b, right: a >> b if right else a << b):
    """One instruction on numbers of 17 bits or more, or on z3's"""
    r, (z, c, n) = list(regs), flags
    op, rd, i = w >> 12, w >> 9 & 7, w & 255
    d, b, carry, sets = r[rd], r[w >> 6 & 7], None, True
    if op == 0:
        fn = w & 7
        a = [lambda: d + b, lambda: d - b, lambda: d & b, lambda: d | b, lambda: d ^ b, lambda: shift(d, b & 15, 0), lambda: shift(d, b & 15, 1), lambda: b][fn]()
        carry = fn < 2
    elif op == 1:
        a, carry = b + (w & 63 | (0xFFC0 if w & 32 else 0)), True
    elif op in (2, 3):
        a, sets = d & 0 | i if op == 2 else i << 8 | d & 255, False         # `d & 0`: a number of the same kind
    elif op == 12:
        a, carry = d - i, True
    elif op == 13:
        a = d & i
    else:
        a = shift(d, w & 15, w >> 4 & 1)
    if sets:
        z, n = pick(word(a) == 0, 1, 0), word(a) >> 15 & 1
        if carry:
            c = a >> 16 & 1
    if op != 12 and rd:
        r[rd] = word(a)
    return r, (z, c, n)


def after(way, state, **k):
    for w in way:
        state = run(w, *state, **k)
    return state


def proved(way, new, before, need, have=0, there=0):
    """For every state that can come: the same in all registers and flags that are needed, and register `there` holds then what `have` held"""
    r = [z3.BitVec(f"r{k}", 32) for k in range(8)]
    f = [z3.BitVec(x, 32) for x in "zcn"]
    s = z3.Solver()
    s.set("timeout", 60000)
    for v, x in zip(before[0], r):
        s.add(x & M & ~v.may == 0, x & v.ones == v.ones, z3.ULE(x, M)) if isinstance(v, Bits) else s.add(z3.Or([x == k for k in v]))
    for v, x in zip(before[1], f):
        s.add(z3.ULE(x, 1) if v is None else x == v)
    how = dict(pick=lambda c, a, b: z3.If(c, z3.BitVecVal(a, 32), z3.BitVecVal(b, 32)), shift=lambda a, b, right: z3.LShR(a, b) if right else a << b)
    a, b = (after(x, (r, f), **how) for x in (way, new))
    s.add(z3.Or([a[0][have] != b[0][there]] + [x != y for k, (x, y) in enumerate(zip([*a[0], *a[1]], [*b[0], *b[1]])) if k in need]))
    return s.check() == z3.unsat


def windows(flow, longest=4):
    """(address, instructions, what can be before, what is needed behind, the register that an OUT or ST behind them puts out and nobody needs any more, or 0)"""
    comes = {}
    for a, to in flow.next.items():
        for d in to:
            comes.setdefault(d, set()).add(a)
    for a in sorted(flow.before):
        way = []
        for x in range(a, min(a + longest, flow.end)):
            if x not in flow.before or x in flow.data or flow.word(x) >> 12 not in CALCULATES or x > a and (x in flow.places or comes[x] != {x - 1}):
                break
            way.append(flow.word(x))
            need, then = frozenset(flow.later[x]), x + 1
            rd = flow.word(then) >> 9 & 7 if then in flow.before and then not in flow.places and comes[then] == {x} and flow.word(then) >> 12 in (5, 7) else 0
            if rd and rd not in flow.later[then] and not (flow.word(then) >> 12 == 5 and flow.word(then) >> 6 & 7 == rd):
                yield a, tuple(way), flow.before[a], need - {rd}, rd
            else:
                yield a, tuple(way), flow.before[a], need, 0


def at_hand(way, before, need, r):
    """Instructions with the registers of these, and with numbers that have to do with theirs"""
    use, numbers = {0}, {0, 1, 255}
    for w in way:
        use |= {w >> 9 & 7} | ({w >> 6 & 7} if w >> 12 < 2 else set())
        numbers |= {w & 15, 16 - (w & 15) & 15} if w >> 12 == 14 else {w & 63, 64 - (w & 63) & 63} if w >> 12 == 1 else {w & 255, (w & 255) - 1 & 255, (w & 255) + 1 & 255, ~w & 255} if w >> 12 else set()
    use, out = sorted(use), set()
    for d in use:
        out |= {d << 9 | b << 6 | fn for b in use for fn in range(8)} | {1 << 12 | d << 9 | b << 6 | k for b in use for k in numbers | {63} if k < 64}
        if d:
            out |= {op << 12 | d << 9 | k for op in (2, 3, 12, 13) for k in numbers} | {14 << 12 | d << 9 | k & 15 | right for k in numbers if k < 16 for right in (0, 16)}
    out = sorted(out)
    return out if len(out) <= FEW else sorted(r.sample(out, FEW))


def question(n, way, before, need, have=0, count=64):
    """What search.cpp wants to know. The examples like the numbers that the instructions speak about, or a value would hardly ever be equal to one of them"""
    r = random.Random(0)
    numbers = [0, 1, M] + [(w & 255) + d & M for w in way if w >> 12 in (2, 12, 13) for d in (0, 1, -1)] + [1 << (w & 15) for w in way if w >> 12 == 14]

    def draw(v, one):
        if not isinstance(v, Bits):
            return r.choice(sorted(v))
        x = r.choice(numbers) if r.random() < 0.4 else one if r.random() < 0.4 else r.getrandbits(r.choice((8, 16, 16)))
        return x & v.may | v.ones
    first = []
    for k in range(count):
        one = r.getrandbits(16)
        first.append(([0] + [draw(v, one) for v in before[0][1:]], tuple(r.randrange(2) if f is None else f for f in before[1])))
    few = at_hand(way, before, need, r) if len(way) > 3 else []
    states = first + [after(way, s) for s in first]
    return " ".join(map(str, [n, len(way) - 1, count, sum(1 << k for k in need) | have << 11, len(few), *few] + [x for regs, flags in states for x in (*regs, *flags)]))


def tool():
    exe = os.path.join(tempfile.gettempdir(), f"shorter-{int(os.path.getmtime(os.path.join(HERE, 'search.cpp')))}")
    if not os.path.exists(exe):
        subprocess.run(["g++", "-O3", "-march=native", "-o", f"{exe}-{os.getpid()}", os.path.join(HERE, "search.cpp")], check=True)
        os.rename(f"{exe}-{os.getpid()}", exe)
    return exe


class Search:
    """Remembers what it has been asked, in the file `memory` too"""

    def __init__(self, memory=None):
        self.path, self.known = memory, {}
        if memory and os.path.exists(memory):
            self.known = json.load(open(memory))

    @staticmethod
    def key(way, before, need, have=0):
        what = [repr(tidy(v)) if isinstance(v, Bits) else sorted(v) for v in before[0]]         # of every register: the shorter way may read one that `way` doesn't
        return json.dumps([way, what, before[1], sorted(need), have])

    def ask(self, some):
        """Fills in what it doesn't know yet about [(way, before, need, have)]: (the shorter way, the register that has the number) or None"""
        new = {}
        for w in some:
            k = self.key(*w)
            if k not in self.known:
                new[k] = w
        asked = list(new.items())
        if not asked:
            return
        text = "\n".join(question(n, *w) for n, (_, w) in enumerate(asked)) + "\n"
        found = {}
        for line in subprocess.run([tool()], input=text, capture_output=True, text=True, check=True).stdout.splitlines():
            n, there, *way = line.split()
            if there != "done":
                found.setdefault(int(n), []).append(([int(w) for w in way], int(there)))
        for n, (k, (way, before, need, have)) in enumerate(asked):
            self.known[k] = next((x for x in sorted(found.get(n, []), key=lambda x: len(x[0])) if proved(way, x[0], before, need, have, x[1])), None)
        if self.path:
            with open(self.path + ".new", "w") as f:
                json.dump(self.known, f)
            os.replace(self.path + ".new", self.path)

    def __getitem__(self, w):
        return self.known[self.key(*w)]


def read_as_data(flow, promise=False):
    """The words of the program that one of its own LDs may read: they must stay as they are, or the program sees that they are others. The memory answers to 0x0000 to 0x3FFF and repeats
    every 512 words. Where the analysis can't tell the address, every word counts that it can't rule out, unless somebody promises that such an LD never reads code"""
    own = set()
    for a, (r, *_) in flow.before.items():
        w = flow.word(a)
        if a in flow.data or w >> 12 != 4:
            continue
        v, k = r[w >> 6 & 7], (w & 63) - 2 * (w & 32)
        if promise and isinstance(v, Bits):
            continue
        for x in range(flow.origin, flow.end):
            for y in range(x % 512, 0x4000, 512):
                y = y - k & M
                if y & ~v.may == 0 and y & v.ones == v.ones if isinstance(v, Bits) else y in v:
                    own.add(x)
                    break
    return own


def shorten(words, origin, flow_of, search, longest=4, promise=False):
    """([(address, old, new)], the program with the new instructions and a `nop` for every one that it saves: as long as before, and as slow). `promise`: no LD whose
    address the analysis can't tell reads an instruction"""
    words, done = list(words), []
    own = read_as_data(flow_of(words), promise)
    while True:
        flow = flow_of(words)
        some = [w for w in windows(flow, longest) if own.isdisjoint(range(w[0], w[0] + len(w[1]) + bool(w[4])))]
        search.ask([w[1:] for w in some])
        better = [(len(way) - len(found[0]), a, way, *found) for a, way, *rest in some for found in [search[(way, *rest)]] if found]
        if not better:
            return done, words
        _, a, way, new, there = max(better, key=lambda x: (x[0], -len(x[2]), -x[1]))
        where = next(w[4] for w in some if w[:2] == (a, way))
        words[a - origin:a - origin + len(way)] = new + [NOP] * (len(way) - len(new))
        if where:
            at = a - origin + len(way)
            way, new = (*way, words[at]), [*new, words[at] & ~0xE00 | there << 9]
            words[at] = new[-1]
        done.append((a, way, tuple(new)))


def of_file(path, search, promise=False):
    p = json.load(open(path))
    return p, *shorten(p["words"], p["origin"], lambda words: of_text(p["text"], words, p["origin"]), search, promise=promise)


def show(w):
    op, rd, rs = w >> 12, w >> 9 & 7, w >> 6 & 7
    if op == 0:
        return f"{'add sub and or xor shl shr mov'.split()[w & 7]} r{rd}, r{rs}"
    if op == 1:
        return f"addi r{rd}, r{rs}, {(w & 63) - 2 * (w & 32)}"
    if op in (5, 7):
        return f"st r{rd}, [r{rs}+{w & 63}]" if op == 5 else f"out r{rd}, {w & 255:#x}"
    if op == 14:
        return f"{'shr' if w & 16 else 'shl'}i r{rd}, {w & 15}"
    return f"{ {2: 'ldi', 3: 'lui', 12: 'cmpi', 13: 'andi'}[op]} r{rd}, {w & 255:#x}"


if __name__ == "__main__":
    search, total = Search(os.environ.get("MEMORY")), [0, 0, 0]
    promise = "--code-is-not-data" in sys.argv
    for path in [x for x in sys.argv[1:] if x[:2] != "--"]:
        try:
            p, done, _ = of_file(path, search, promise)
        except KeyError:                        # a text that is only a piece of a program
            continue
        saved = sum(len(old) - len(new) for _, old, new in done)
        total = [a + b for a, b in zip(total, (1, len(p["words"]), saved))]
        print(f"{os.path.basename(path)} {p['by']}: {len(p['words'])} words, {saved} less")
        for a, old, new in done:
            print(f"   {a:3}: {'; '.join(map(show, old))}  ->  {'; '.join(map(show, new)) or 'nothing'}", flush=True)
    print(f"{total[0]} programs, {total[1]} words, {total[2]} less")
