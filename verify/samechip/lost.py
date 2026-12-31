"""Synthesis may drop the names of registers: with sleeping registers (../asleep) it did so for r1 to r7 of the byte-engine, and the comparison
by names then reports each of them as a difference. This gives a nameless register the name of the register of the source that takes the same
values when a load writes it, in many random states. It is only a guess: the solver compares both like all the others, and a wrong guess shows
up as a difference."""

import random

import same

WIDTH = 4096
FULL = (1 << WIDTH) - 1


def values(side, known, forced):
    """A function that gives what a net is worth in WIDTH random cases. Nets of the same name get the same numbers on both sides."""
    v = {"0": 0, "1": FULL}

    def source(b):
        names = sorted(side.names[b])
        for n in names:
            if n in forced:
                return FULL * forced[n]
        return random.Random(next((n for n in names if n in known), f"{id(side)} {b}")).getrandbits(WIDTH)

    def value(b):
        todo = [b]
        while todo:
            x = todo[-1]
            if x in v:
                todo.pop()
            elif x not in side.driver:
                v[x] = source(x)
            else:
                kind, ins = side.driver[x]
                miss = [i for i in ins if i not in v]
                if miss:
                    todo += miss
                    continue
                a = [v[i] for i in ins]
                v[x] = {"$_AND_": lambda: a[0] & a[1], "$_OR_": lambda: a[0] | a[1], "$_XOR_": lambda: a[0] ^ a[1], "$_NOT_": lambda: ~a[0],
                        "$_BUF_": lambda: a[0], "$_NAND_": lambda: ~(a[0] & a[1]), "$_NOR_": lambda: ~(a[0] | a[1]), "$_XNOR_": lambda: ~(a[0] ^ a[1]),
                        "$_ANDNOT_": lambda: a[0] & ~a[1], "$_ORNOT_": lambda: a[0] | ~a[1], "$_MUX_": lambda: (a[1] & a[2]) | (a[0] & ~a[2])}[kind]() & FULL
        return v[b]
    return value


def name(d):
    """Names for the nameless ones among r1 to r7, written into d["gate"]. Returns how many."""
    g, h = same.Side(d["gold"]), same.Side(d["gate"])
    ours, theirs = ({n: b for b in s.reg for n in s.names[b]} for s in (g, h))
    nameless = [b for b in h.reg if not h.names[b] & set(ours)]
    free = lambda s: {n for b in s.names if b not in s.driver for n in s.names[b]}                      # noqa: E731
    known, done = set(theirs) & set(ours) | set(g.ports) & set(h.ports) | free(g) & free(h), 0
    # the clock on which a load ends: the byte-engine's state as a number (S_MWAIT = 4) or with a register for each state (2, see chip.py)
    state = {f"u.u_be.state[{k}]": (2 if "u.u_be.state[3]" in ours else 4) >> k & 1 for k in range(6)}
    ends = {"u.rst": 0, "clk": 1, "clk[0]": 1, "u.rd2": 1, "u.rd_by_be2": 1, "u.u_be.d2": 1, **state}
    for r in range(1, 8):
        lost = [n for i in range(16) for n in [f"u.u_be.r[{r}][{i}]"] if n in ours and n not in theirs]
        if not lost:
            continue
        forced = {**ends, **{f"u.u_be.ld_rd[{k}]": r >> k & 1 for k in range(3)}}
        a, b = values(g, known, forced), values(h, known, forced)
        left, right = [(n, a(g.reg[ours[n]])) for n in lost], [(q, b(h.reg[q])) for q in nameless]
        apart = lambda x, y: (x[1] ^ y[1]).bit_count()                                                  # noqa: E731
        for x in left:                                                  # the closest one, if both find each other closest
            y = min(right, key=lambda y: apart(x, y))
            if min(left, key=lambda z: apart(z, y)) is x:
                d["gate"]["netnames"][x[0]] = {"bits": [y[0]]}
                done += 1
    return done
