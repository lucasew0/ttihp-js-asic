"""Mistakes in a finished netlist, one at a time: does chip.py find them?   python samechip/plant.py SRC NETLIST.nl.v FROM TO

Kinds in turn: a gate of the other kind, two inputs of one gate swapped where the order matters, two registers of which each
gets what the other should get, a register whose input is upside down, one word bit of the program store fed from its neighbour."""

import os
import random
import re
import sys
import tempfile

import chip

CELL = re.compile(r"^ +(sg13cmos5l_\w+) (\\\S+ |\S+) ?\((.*?)\);", re.S | re.M)


def other(name):
    return name.replace("nand2_", "NOR").replace("nor2_", "nand2_").replace("NOR", "nor2_")


def plant(text, seed):
    r, cells = random.Random(seed), list(CELL.finditer(text))
    pins = lambda m: dict(re.findall(r"\.(\w+)\s*\(((?:[^()])*)\)", m[3]))                     # noqa: E731
    of = lambda *names: [m for m in cells if any(m[1].startswith("sg13cmos5l_" + n) for n in names)]     # noqa: E731
    edits, kind = [], seed % 5
    if kind == 0:
        m = r.choice(of("nand2_", "nor2_"))
        edits, what = [(m, m[0].replace(m[1], other(m[1]), 1))], f"{m[1]} is a {other(m[1])}"
    elif kind == 1:
        m = r.choice(of("nand2b_", "nor2b_"))
        p = pins(m); a, b = [k for k in p if k not in "XY"]
        new = m[0].replace(f".{a}(", ".?(").replace(f".{b}(", f".{a}(").replace(".?(", f".{b}(")
        edits, what = [(m, new)], f"{m[1]} with its inputs swapped"
    elif kind in (2, 4):
        some = of("dfrbpq_") if kind == 2 else of("dlhq_")
        m = r.choice(some)
        bit = lambda x: pins(x)["Q"].split("[")[-1]                                             # noqa: E731
        n = r.choice([n for n in some if n is not m and pins(n)["D"] != pins(m)["D"] and (kind == 2 or bit(n) != bit(m))])
        d, e = pins(m)["D"], pins(n)["D"]
        edits = [(m, m[0].replace(f".D({d})", f".D({e})"))] + ([(n, n[0].replace(f".D({e})", f".D({d})"))] if kind == 2 else [])
        what = "two registers with each other's input" if kind == 2 else "a bit of the program store with another bit's input"
    else:
        m = r.choice(of("dfrbpq_"))
        d = pins(m)["D"]
        edits, what = [(m, f" sg13cmos5l_inv_1 planted (.A({d}),\n    .Y(planted_n));\n" + m[0].replace(f".D({d})", ".D(planted_n)"))], "a register with its input upside down"
    for m, new in sorted(edits, key=lambda x: -x[0].start()):
        assert new != m[0]
        text = text[:m.start()] + new + text[m.end():]
    return text, what


if __name__ == "__main__":
    text = open(sys.argv[2]).read()
    for seed in range(int(sys.argv[3]), int(sys.argv[4])):
        with tempfile.TemporaryDirectory() as t:
            broken, what = plant(text, seed)
            os.makedirs(t + "/in")
            open(t + "/in/net.v", "w").write(broken)
            r = chip.compare(sys.argv[1], t + "/in/net.v", t, quiet=True)
            print(seed, "found" if r["differ"] else "NOT FOUND", what, r["differ"][:4], flush=True)
