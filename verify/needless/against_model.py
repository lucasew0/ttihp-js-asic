"""python needless/against_model.py SEED 0 2000: is what `flow.py` says true? Random programs, run by the golden model of the byte-engine with random numbers from outside.

  values    in front of every instruction each register and flag has a value that the analysis allows, and no way is gone that it doesn't know
  finds     with a `nop` in place of each instruction without use (and a branch that always goes made unconditional) the program does the same to the world outside"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

from flow import Bits, Flow  # noqa: E402
from model.byte_engine import BUS, SLEEP, ByteEngine  # noqa: E402

NOP = 0xF000


def drawn(r, n=None):
    """A program with loops, calls and few registers, so that things meet"""
    n, words = n or r.randint(8, 40), []
    regs = r.sample(range(1, 8), r.randint(2, 4)) + [0]
    R = lambda: r.choice(regs)
    for a in range(n):
        k = r.random()
        near = max(-a, min(n - 1 - a, r.randint(-6, 8))) & 255
        if k < 0.25:
            w = R() << 9 | R() << 6 | r.randrange(8)
        elif k < 0.40:
            w = 1 << 12 | R() << 9 | R() << 6 | r.choice((0, 1, 2, 63, 62, r.randrange(64)))
        elif k < 0.52:
            w = r.choice((2, 2, 2, 3)) << 12 | R() << 9 | r.choice((0, 1, 2, 3, 255, r.randrange(256)))
        elif k < 0.60:
            w = r.choice((12, 13)) << 12 | R() << 9 | r.choice((0, 1, 2, 3, 15, r.randrange(256)))
        elif k < 0.66:
            w = 14 << 12 | R() << 9 | r.randrange(2) << 4 | r.randrange(16)
        elif k < 0.84:
            w = 8 << 12 | r.randrange(8) << 8 | near
        elif k < 0.88:
            w = 9 << 12 | R() << 9 | r.randrange(n)
        elif k < 0.90:
            w = 10 << 12 | R() << 6
        elif k < 0.94:
            w = r.choice((6, 7)) << 12 | R() << 9 | r.randrange(256)
        elif k < 0.98:
            w = r.choice((4, 5)) << 12 | R() << 9 | R() << 6 | r.randrange(64)
        else:
            w = r.choice((NOP, 0xF001, 0xF001, 0xB001))
        words.append(w)
    return words


def allowed(v, x):
    return v.ones & ~x == 0 and x & ~v.may == 0 if isinstance(v, Bits) else x in v


def run(words, origin, seed, flow=None, most=300, needless=(), unseen=()):
    """What the program does outside: [(write?, address, data)]. `needless`: places where a nop stands instead, which don't count as steps. `unseen`: loads that nobody needs, they are
    not compared"""
    r, m, out, last = random.Random(seed), ByteEngine(), [], None
    m.pc, n, idle = origin, 0, 0
    while n < most and idle < 3000:
        pc = m.pc
        if not origin <= pc < origin + len(words):
            return out
        if flow is not None:
            assert pc in flow.before, f"{pc}: the analysis says that it never runs"
            assert last is None or pc in flow.next[last], f"{last} -> {pc}: a way that the analysis doesn't know"
            regs, flags, _ = flow.before[pc]
            for i in range(8):
                assert allowed(regs[i], m.r[i]), f"{pc}: r{i} is {m.r[i]:#x}, the analysis says {regs[i]}"
            for f, x in zip(flags, (m.z, m.c, m.n)):
                assert f is None or f == x, f"{pc}: flags {(m.z, m.c, m.n)}, the analysis says {flags}"
        last, m.ir, m.pc = pc, words[pc - origin], (pc + 1) & 511
        m.execute()
        idle += pc in needless
        n += pc not in needless
        if m.stopped:                       # the host starts it again, without a reset
            out.append("halt")
            m.stopped = m.halted = 0
        if m.phase == SLEEP:
            m.phase = 0
        if m.phase == BUS:
            m.phase = m.req = 0
            if m.we:
                out.append((1, m.addr, m.data))
            else:
                v = 0x5A5A
                if pc not in unseen:
                    v = r.choice((0, 1, r.getrandbits(3), r.getrandbits(16)))
                    out.append((0, m.addr, v))
                m.set_reg(m.dest, v)
                m.flags(v)
    return out


def without(words, origin, finds):
    out, gone = list(words), set()
    for a, what in finds:
        i = a - origin
        if what == "always goes":
            out[i] = words[i] & 0xF0FF
        elif what != "never run":
            out[i] = NOP
            gone.add(a)
    return out, gone


def check(words, origin, seed, names=(), runs=4):
    """-> the finds. Raises if one is wrong"""
    f = Flow(words, origin, names)
    finds = f.finds()
    finds = [x for x in finds if not x[1].startswith(("runs", "writes"))]
    loads = {a for a, w in finds if w == "no use" and words[a - origin] >> 12 == 4}
    # one at a time (two that stand for each other may not both go), and all without use together
    several = [[x] for x in finds if x[1] != "never run"] + [[x for x in finds if x[1] == "no use"]]
    for k in range(runs):
        before = run(words, origin, f"{seed}/{k}", f, unseen=loads)
        for some in several:
            changed, gone = without(words, origin, some)
            after = run(changed, origin, f"{seed}/{k}", needless=gone, unseen=loads)
            n = min(len(before), len(after))
            assert before[:n] == after[:n], f"{some}: the program does something else"
            assert n or not before or not after
    return finds


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    count = {}
    for i in range(a, b):
        words = drawn(random.Random(f"{seed}/{i}"))
        try:
            for _, what in check(words, 0, f"{seed}/{i}", range(len(words))):
                count[what] = count.get(what, 0) + 1
        except AssertionError as e:
            print(i, e, [hex(w) for w in words])
            sys.exit(1)
    print(b - a, "programs, all as said;", count)
