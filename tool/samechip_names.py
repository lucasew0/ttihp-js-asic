"""python samechip_names.py SRC NETLIST.nl.v (with verify/samechip in PYTHONPATH): like chip.py, for a netlist in which synthesis has lost the names of
some registers. Each nameless register is given the name of the register of the source that takes the same values when a load writes it.
That is only a guess: a wrong one shows up as a difference, because the solver then compares both like all the others."""
import json
import random
import sys
import tempfile

import chip
import same

WIDTH = 256
FULL = (1 << WIDTH) - 1


def values(side, known, forced):
    """a function that gives the value of a net for WIDTH random cases; nets with the same name get the same numbers on both sides"""
    v = {"0": 0, "1": FULL}

    def source(b):
        names = sorted(side.names[b])
        for n in names:
            if n in forced:
                return FULL * forced[n]
        n = next((n for n in names if n in known), None)
        return random.Random(n if n else f"{id(side)} {b}").getrandbits(WIDTH)

    def val(b):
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
                v[x] = {"$_AND_": lambda: a[0] & a[1], "$_OR_": lambda: a[0] | a[1], "$_XOR_": lambda: a[0] ^ a[1], "$_NOT_": lambda: ~a[0], "$_BUF_": lambda: a[0],
                        "$_NAND_": lambda: ~(a[0] & a[1]), "$_NOR_": lambda: ~(a[0] | a[1]), "$_XNOR_": lambda: ~(a[0] ^ a[1]), "$_ANDNOT_": lambda: a[0] & ~a[1],
                        "$_ORNOT_": lambda: a[0] | ~a[1], "$_MUX_": lambda: (a[1] & a[2]) | (a[0] & ~a[2])}[kind]() & FULL
        return v[b]
    return val


def rename(d):
    g, h = same.Side(d["gold"]), same.Side(d["gate"])
    ours = {n: b for b in g.reg for n in g.names[b]}
    theirs = {n for b in h.reg for n in h.names[b]}
    nameless = [b for b in h.reg if not h.names[b] & set(ours)]
    known = (theirs & set(ours)) | (set(g.ports) & set(h.ports))
    known |= {n for b in g.names if b not in g.driver for n in g.names[b]} & {n for b in h.names if b not in h.driver for n in h.names[b]}
    done = 0
    for r in range(1, 8):
        lost = {i: ours[f"u.u_be.r[{r}][{i}]"] for i in range(16) if f"u.u_be.r[{r}][{i}]" not in theirs}
        if not lost:
            continue
        forced = {"u.rst": 0, "u.u_be.d2": 1, "clk": 1, "clk[0]": 1, **{f"u.u_be.ld_rd[{k}]": r >> k & 1 for k in range(3)}}
        a, b = values(g, known, forced), values(h, known, forced)
        next_ = {}
        for q in nameless:
            next_.setdefault(b(h.reg[q]), []).append(q)
        for i, q in lost.items():
            for n, p in enumerate(next_.get(a(g.reg[q]), [])):
                d["gate"]["netnames"][f"u.u_be.r[{r}] [{i}]" if not n else f"copy{n}.r[{r}] [{i}]"] = {"bits": [p]}
                done += 1
    print(f"{len(nameless)} registers of the netlist without a name of ours, {done} named by what a load writes into them")
    return d


if __name__ == "__main__":
    before = same.compare
    same.compare = lambda d, quiet=False, only="": before(rename(d), quiet, only)
    with tempfile.TemporaryDirectory() as t:
        r = chip.compare(sys.argv[1], sys.argv[2], t)
    sys.exit(bool(r["differ"]))
