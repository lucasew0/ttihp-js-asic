"""What a program of the byte-engine can never use: worked out from its machine code, for every input.

First forwards: which values can each register have in front of each instruction? A few exact ones, or the bits that are sure; everything that comes from a port or from the memory can be
anything. A return address is a value like any other, so the ways through subroutines are found by the same means. Then backwards: which registers and flags does any later instruction
still ask for? What is left over is listed by `Flow.finds()`:

  never run       no way leads there
  no use          the result (and the flags) are overwritten or never read on any way
  has it already  the register always holds this value already, and nobody asks for the flags
  one way         a branch that always goes, or never
  runs into       a way leads into a table, or past the end of the program
  writes over     a store whose address is known, and there is an instruction (words that the program sets aside are written as .word)

Taken for granted: the program does not write over its own instructions (a store to a known place is listed; harmless/ proves it for all stores of some programs), the engine starts at its first word or, after a HALT, behind it, and a jump to an address out of the memory
goes to a label or behind a call."""

import re
from collections import defaultdict

MANY = 12                                # exact values of a register that are kept, more become bits
Z, C, N = 8, 9, 10
ALL = frozenset(range(1, 11))
M = 0xFFFF


class Bits:
    """`ones` are sure to be 1, `may` can be 1"""
    __slots__ = ("ones", "may")

    def __init__(s, ones=0, may=M):
        s.ones, s.may = ones, may

    def __eq__(s, o):
        return isinstance(o, Bits) and (s.ones, s.may) == (o.ones, o.may)

    def __hash__(s):
        return hash((s.ones, s.may))

    def __repr__(s):
        return "any" if s.may == M and not s.ones else f"{s.ones:#x}..{s.may:#x}"


ANY = Bits()


def bits(v):
    if isinstance(v, Bits):
        return v
    ones, may = M, 0
    for x in v:
        ones, may = ones & x, may | x
    return Bits(ones, may)


def tidy(v):
    if isinstance(v, Bits):
        return frozenset([v.ones]) if v.ones == v.may else v
    return v if len(v) <= MANY else bits(v)


def join(a, b):
    if a == b:
        return a
    if not isinstance(a, Bits) and not isinstance(b, Bits):
        return tidy(a | b)
    a, b = bits(a), bits(b)
    return Bits(a.ones & b.ones, a.may | b.may)


def each(f, *v):
    """f of every combination, if there are few"""
    if any(isinstance(x, Bits) for x in v):
        return None
    out = {f(*(x for x in c)) & M for c in product(v)}
    return tidy(frozenset(out))


def product(v):
    if not v:
        return [()]
    return [(x, *r) for x in v[0] for r in product(v[1:])]


def low(a, b, carry):
    """Bits of a + b that are sure because everything below is"""
    a, b = bits(a), bits(b)
    sure = ~(a.ones ^ a.may) & ~(b.ones ^ b.may) & M
    k = 0
    while k < 16 and sure >> k & 1:
        k += 1
    m = (1 << k) - 1
    s = (a.ones + b.ones + carry) & m
    top = min(a.may + b.may + carry, 0x1FFFF)
    may = (1 << top.bit_length()) - 1 if top <= M else M
    return Bits(s, (s | ~m) & may & M)


def alu(fn, a, b):
    f = [lambda x, y: x + y, lambda x, y: x - y, lambda x, y: x & y, lambda x, y: x | y, lambda x, y: x ^ y, lambda x, y: x << (y & 15), lambda x, y: x >> (y & 15), lambda x, y: y][fn]
    if fn == 7:
        return b
    v = each(f, a, b)
    if v is not None:
        return v
    p, q = bits(a), bits(b)
    if fn == 0:
        return tidy(low(a, b, 0))
    if fn == 2:
        return tidy(Bits(p.ones & q.ones, p.may & q.may))
    if fn == 3:
        return tidy(Bits(p.ones | q.ones, p.may | q.may))
    if fn == 4:
        sure = ~(p.ones ^ p.may) & ~(q.ones ^ q.may) & M
        return tidy(Bits((p.ones ^ q.ones) & sure, ((p.ones ^ q.ones) & sure) | ((p.may | q.may) & ~sure)))
    if fn in (5, 6) and not isinstance(b, Bits):
        out = None
        for k in {x & 15 for x in b}:
            w = Bits(p.ones << k & M, p.may << k & M) if fn == 5 else Bits(p.ones >> k, p.may >> k)
            out = w if out is None else join(out, w)
        return tidy(out)
    if fn == 6:
        return Bits(0, (1 << p.may.bit_length()) - 1)
    return ANY


def signed(v, w):
    return v - (1 << w) if v >> (w - 1) & 1 else v


def reads_writes(w):
    """-> (registers and flags that are read, that are written). Register 0 is always 0"""
    op, rd, rs, fn = w >> 12, w >> 9 & 7, w >> 6 & 7, w & 7
    r, x = {
        0: ({rs} | ({rd} if fn != 7 else set()), {rd, Z, N} | ({C} if fn < 2 else set())),
        1: ({rs}, {rd, Z, N, C}), 2: (set(), {rd}), 3: ({rd}, {rd}), 4: ({rs}, {rd, Z, N}), 5: ({rs, rd}, set()), 6: (set(), {rd, Z, N}), 7: ({rd}, set()),
        8: ({0: set(), 1: {Z}, 2: {Z}, 3: {C}, 4: {C}, 5: {N}, 6: {N}}.get(w >> 8 & 15, set()), set()),
        9: (set(), {rd}), 10: ({rs}, set()), 11: (set(), set()), 12: ({rd}, {Z, C, N}), 13: ({rd}, {rd, Z, N}), 14: ({rd}, {rd, Z, N}), 15: (set(), set())}[op]
    return r - {0}, x - {0}


class Flow:
    def __init__(s, words, origin=0, names=(), data=()):
        s.words, s.origin, s.end = words, origin, origin + len(words)
        s.places = {a for a in names if origin <= a < s.end} | {origin + i + 1 for i, w in enumerate(words) if w >> 12 == 9} - set(data)     # where a jump may go that nobody can follow
        s.data, s.out = set(data), {}         # out: the last instruction before the program runs into its tables or past its end
        s.lost = False                      # did it jump to a place that nobody can know?
        s.before, s.next = {}, defaultdict(set)
        s.taken = defaultdict(set)          # branch -> which ways are possible
        s.forward()
        s.backward()

    def word(s, a):
        return s.words[a - s.origin]

    # a state is a tuple of 8 registers, 3 flags (0, 1 or None) and what the flags speak about: (register, number) if they come from register - number
    def forward(s):
        work = []

        def go(src, dst, state):
            if src is not None:
                s.next[src].add(dst)
            if not s.origin <= dst < s.end or dst in s.data:
                s.out[src] = "" if s.word(src) >> 12 == 10 else "runs into a table" if dst in s.data else "runs out of the program"
                return
            old = s.before.get(dst)
            new = state if old is None else (tuple(map(join, old[0], state[0])), tuple(a if a == b else None for a, b in zip(old[1], state[1])), old[2] if old[2] == state[2] else None)
            if new != old:
                s.before[dst] = new
                work.append(dst)
        zero = frozenset([0])
        go(None, s.origin, ((zero,) * 8, (0, 0, 0), None))
        while work:
            a = work.pop()
            for dst, state in s.step(a, *s.before[a]):
                go(a, dst, state)

    def step(s, a, r, f, about):
        w = s.word(a)
        op, rd, rs, imm = w >> 12, w >> 9 & 7, w >> 6 & 7, w & 255
        new, flags, c, on = None, None, f[1], None
        if op == 0:
            new = flags = alu(w & 7, r[rd], r[rs])
            if w & 7 < 2:
                c = None
                if not isinstance(r[rd], Bits) and not isinstance(r[rs], Bits):
                    cs = {int(x + y > M) if w & 7 == 0 else int(x < y) for x in r[rd] for y in r[rs]}
                    c = cs.pop() if len(cs) == 1 else None
            on = (rd, 0)
        elif op == 1:
            k = signed(w & 63, 6) & M
            new = flags = each(lambda x: x + k, r[rs]) if not isinstance(r[rs], Bits) else tidy(low(r[rs], frozenset([k]), 0))
            cs = {int(x + k > M) for x in r[rs]} if not isinstance(r[rs], Bits) else {0, 1}
            c, on = cs.pop() if len(cs) == 1 else None, (rd, 0)
        elif op == 2:
            new = frozenset([imm])
        elif op == 3:
            new = each(lambda x: imm << 8 | x & 255, r[rd]) if not isinstance(r[rd], Bits) else tidy(Bits(imm << 8 | r[rd].ones & 255, imm << 8 | r[rd].may & 255))
        elif op in (4, 6):
            new = flags = ANY
            on = (rd, 0)
        elif op == 9:
            new = frozenset([a + 1])
        elif op == 12:
            v = r[rd]
            flags = each(lambda x: x - imm, v) or (ANY if (imm & ~bits(v).may or bits(v).ones & ~imm) == 0 else "not 0")
            c = None
            if not isinstance(v, Bits):
                cs = {int(x < imm) for x in v}
                c = cs.pop() if len(cs) == 1 else None
            elif bits(v).ones >= imm:
                c = 0
            elif bits(v).may < imm:
                c = 1
            on = (rd, imm)
        elif op == 13:
            new = flags = alu(2, r[rd], frozenset([imm]))
            on = (rd, 0)
        elif op == 14:
            new = flags = alu(6 if w >> 4 & 1 else 5, r[rd], frozenset([w & 15]))
            on = (rd, 0)
        if op == 8:
            cond, dst, no = w >> 8 & 15, (a + 1 + signed(imm, 8)) & 511, a + 1
            z, c, n = f
            value = {0: 1, 1: z, 2: None if z is None else 1 - z, 3: c, 4: None if c is None else 1 - c, 5: n, 6: None if n is None else 1 - n}.get(cond, 0)
            out = []
            if value != 0:
                out.append((dst, s.know(cond, True, r, f, about)))
            if value != 1:
                out.append((no, s.know(cond, False, r, f, about)))
            out = [(d, x) for d, x in out if x]
            s.taken[a] = {d == dst and i == 0 and value != 0 for i, (d, _) in enumerate(out)}
            return out
        if op == 10:
            if isinstance(r[rs], Bits):
                s.lost = s.lost or a + 1                    # anywhere
                anything = ((frozenset([0]), *(ANY,) * 7), (None,) * 3, None)
                return [(x, anything) for x in s.places]
            return [(x & 511, (r, f, about)) for x in r[rs]]
        if op == 15 and w & 1:              # the host may start it again without a reset: then it goes on behind the HALT, with everything as it was
            return [(a + 1, (r, f, about))] if a + 1 < s.end and a + 1 not in s.data else []
        if flags is not None:
            if flags == "not 0":
                z, n = 0, None
            elif isinstance(flags, Bits):
                z, n = 0 if flags.ones else None, 1 if flags.ones >> 15 else 0 if not flags.may >> 15 else None
            else:
                zs, ns = {int(x == 0) for x in flags}, {x >> 15 for x in flags}
                z, n = zs.pop() if len(zs) == 1 else None, ns.pop() if len(ns) == 1 else None
            f, about = (z, c, n), on if on and on[0] else None
        if new is not None and rd:
            r = (*r[:rd], new, *r[rd + 1:])
            if flags is None and about and about[0] == rd:
                about = None
        if op == 9:
            return [(w & 511, (r, f, about))]
        return [(a + 1, (r, f, about))]

    @staticmethod
    def know(cond, taken, r, f, about):
        """What is known behind a branch: the flag, and for `beq`/`bne` the register too. None: this way can't happen"""
        z, c, n = f
        want = int(taken) if cond in (1, 3, 5) else int(not taken)
        if cond in (1, 2):
            z = want
            if about:
                q, k = about
                v = r[q]
                if want:
                    v = frozenset([k]) if isinstance(v, Bits) else v & {k}
                elif not isinstance(v, Bits):
                    v = v - {k}
                if not isinstance(v, Bits) and not v:
                    return None
                r = (*r[:q], v, *r[q + 1:])
        elif cond in (3, 4):
            c = want
        elif cond in (5, 6):
            n = want
        return r, (z, c, n), about

    def backward(s):
        s.live, s.later = {a: frozenset() for a in s.before}, {}
        back = defaultdict(set)
        for a, ds in s.next.items():
            for d in ds:
                back[d].add(a)
        work = set(s.before)
        while work:
            a = work.pop()
            out = frozenset().union(*(s.live[d] if d in s.live else ALL for d in s.next[a])) if s.next[a] else frozenset()
            s.later[a] = out
            r, x = reads_writes(s.word(a))
            if s.idle(a, out):
                r = set()                   # nobody needs what it makes, so nobody needs what it reads
            now = frozenset(out - x | r)
            if now != s.live[a]:
                s.live[a] = now
                work |= back[a]

    def idle(s, a, out):
        w = s.word(a)
        op = w >> 12
        if op in (5, 6, 7, 8, 9, 10, 11, 15):
            return False
        if op == 4:                         # reading a port through a pointer does something
            v = low(s.before[a][0][w >> 6 & 7], frozenset([signed(w & 63, 6) & M]), 0)
            if v.may >> 15:
                return False
        return not reads_writes(w)[1] & out

    def finds(s):
        out = []
        for a in range(s.origin, s.end):
            w = s.word(a)
            if a not in s.before:
                out += [(a, "never run")] * (a not in s.data)
                continue
            if s.out.get(a):
                out.append((a, s.out[a]))
            (r, _, _), later = s.before[a], s.later[a]
            op, rd = w >> 12, w >> 9 & 7
            if op == 5:
                to = each(lambda x: x + signed(w & 63, 6), r[w >> 6 & 7])
                if isinstance(to, frozenset) and any(x < 0x4000 and s.origin <= x & 511 < s.end and (x & 511) not in s.data for x in to):
                    out.append((a, "writes over the program"))
            if op == 8 and w >> 8 & 15 and len(s.next[a]) == 1 and a + 1 not in s.next[a]:
                out.append((a, "always goes"))
            elif op == 8 and len(s.next[a]) == 1 and a + 1 in s.next[a]:
                out.append((a, "never goes" if w >> 8 & 15 else "goes to the next word"))
            elif s.idle(a, later):
                out.append((a, "no use"))
            elif op in (0, 1, 2, 3, 13, 14) and rd and not reads_writes(w)[1] & {Z, C, N} & later and not isinstance(r[rd], Bits) and len(r[rd]) == 1:
                n = s.step(a, *s.before[a])
                if n and n[0][1][0][rd] == r[rd]:
                    out.append((a, "has it already"))
        return out


def places(text, origin=0):
    """[(address, name, is it an instruction?)] of all labels, and {address: number of the line in the text}"""
    a, waiting, out, line_of = origin, [], [], {}
    for n, raw in enumerate(text.splitlines()):
        line = raw.split(";", 1)[0].split("#", 1)[0].strip()
        if not line or re.fullmatch(r"([A-Za-z_]\w*)\s*=\s*(.+)", line):
            continue
        while m := re.match(r"^([A-Za-z_]\w*):\s*(.*)$", line):
            waiting.append(m[1])
            line = m[2].strip()
        if not line:
            continue
        op = line.split()[0].lower()
        out += [(a, x, op != ".word") for x in waiting]
        waiting = []
        for _ in range(2 if op == "li" else 1):
            line_of[a] = n
            a += 1
    return out + [(a, x, False) for x in waiting], line_of


def tables(text, origin=0):
    """What `Flow` wants to know beside the words: where the labels before instructions are, and which words are data"""
    names, line_of = places(text, origin)
    lines = text.splitlines()
    return [a for a, _, code in names if code], [a for a, n in line_of.items() if ".word" in lines[n].split(";")[0]]


def of_text(text, words, origin=0):
    return Flow(words, origin, *tables(text, origin))
