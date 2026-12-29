"""python heldout/table.py: the drawn protocols as a table for docs/protocols.md. Runs each once, so every number in it is measured (2 minutes)."""

import multiprocessing
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import draw  # noqa: E402
import run  # noqa: E402
from listen import EARS  # noqa: E402
from bench import CLOCK_NS, Bench  # noqa: E402

BOTH = set("cec dali iec ieee488 gpib mcs48 swim dsi microwire sdcard_sd avr_pdi mdio maple_bus sda2506 lpc am230x".split())


def source(name):
    """What the comment above a program says it is, and where it stands"""
    for f in ("round1.py", "round2.py", "round3.py", "round4.py"):
        lines = open(os.path.join(HERE, f)).read().split("\n")
        for i, line in enumerate(lines):
            if line.startswith(f"def {name}("):
                title = next(m.group(1) for m in (re.match(r"# -{9,} (.*)", x) for x in reversed(lines[:i])) if m)
                return title, f"{f}#L{i + 1}"


def shortest(pins, wires):
    """ns between the two changes of one wire that are nearest to each other"""
    best = None
    for p in set(wires.values()):
        at = [n for (n, v), (_, was) in zip(pins[1:], pins) if (v ^ was) >> p & 1]
        for a, b in zip(at, at[1:]):
            best = min(best or 1 << 60, b - a)
    return best * CLOCK_NS


def one(name):
    b, pulses = Bench(f"{name} 1"), []
    expect = b.expect

    def look(decoder, wires, *a, **k):
        pulses.append(shortest(b.pins, wires))
        expect(decoder, wires, *a, **k)
    b.expect = look
    run.HAVE[name](b)
    return name, len(b.programs), sum(b.programs.values()), min(pulses), sum(len(w) for _, w in b.results), all(g == w for g, w in b.results)


def show(ns):
    return f"{ns:.0f} ns" if ns < 1000 else f"{ns / 1000:.3g} us" if ns < 1e6 else f"{ns / 1e6:.3g} ms"


if __name__ == "__main__":
    print("| Drawn | sigrok's name | What it is | The chip plays | Shortest pulse | Engines, instructions | Read back by sigrok |\n|---|---|---|---|---|---|---|")
    with multiprocessing.Pool() as pool:
        for i, (name, engines, size, ns, lines, ok) in enumerate(pool.imap(one, draw.ORDER)):
            title, place = source(name)
            print(f"| {i + 1} | [`{name}`](../verify/heldout/{place}) | {title} | {'both ends' if name in BOTH else 'the sender; a second chip hears it' if name in EARS else 'the sender'} | {show(ns)} "
                  f"| {engines}, {size} | {f'all {lines} lines' if ok else '**wrong**'} |", flush=True)
