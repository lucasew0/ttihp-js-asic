"""python silicon/checks.py FILE [COUNT]: write the checks as a file that any host can play to a real chip.

Every line is one step in JSON: ["pins", uio, ui] sets what the board drives (uio only where the chip lets go: a pull-up or a
pull-down), ["reset"], ["wait", clocks] at 60 MHz or longer, ["spi", bytes out, bytes that must come back or null]. The answers come
from the simulated Verilog. `run` plays the steps through functions of the host and returns the steps that went wrong."""

import json
import os
import random
import sys

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), x) for x in ("..", "../relations", "../fuzz", "../../sw", ".")]
from selfcheck import Tester  # noqa: E402
from world import Board  # noqa: E402


class Writer(Board):
    """The simulated chip, and a list of everything the host does to it"""

    def __init__(self):
        self.steps, self.kind, self.inside = [], None, 0
        super().__init__()
        self.steps = []

    def clock(self, n=1, rst_n=1):
        if not rst_n:
            self.steps.append(["reset"])
        elif not self.inside:
            if self.steps and self.steps[-1][0] == "wait":
                self.steps[-1][1] += n
            else:
                self.steps.append(["wait", n])
        super().clock(n, rst_n)

    def transfer(self, data):
        pins = ["pins", self.uio, self.ui]
        if pins != next((s for s in reversed(self.steps) if s[0] == "pins"), None):
            self.steps.append(pins)
        self.inside = 1
        got = super().transfer(data)
        self.inside = 0
        self.steps.append(["spi", bytes(data).hex(), bytes(got[4:]).hex() if self.kind else None])
        return got


def check(kind, seed, k):
    """The steps of one check, which begins with a reset"""
    w = Writer()
    t = Tester(w, lambda *_: None)
    t.turn = k
    getattr(t, kind)(random.Random(f"{kind} {seed} {k}"))
    return [["reset"], *w.steps]


def checks(seed="silicon", count=24):
    yield check("registers", seed, 0)
    yield check("inputs", seed, 0)
    for k in range(count):
        for kind in ("random", "wide", "busy", "listen", "slow")[:5 if k < 4 else 4]:
            yield check(kind, seed, k)


def run(steps, reset, pins, wait, spi):
    """spi(bytes) returns as many bytes. Returns [(number of the step, wanted, got)]."""
    wrong = []
    for n, (what, *a) in enumerate(steps):
        if what == "spi":
            got = spi(bytes.fromhex(a[0]))
            if a[1] is not None and bytes(got[4:]).hex() != a[1]:
                wrong.append((n, a[1], bytes(got[4:]).hex()))
        else:
            dict(reset=reset, pins=pins, wait=wait)[what](*a)
    return wrong


if __name__ == "__main__":
    with open(sys.argv[1], "w") as f:
        for steps in checks(count=int(sys.argv[2]) if len(sys.argv) > 2 else 24):
            f.write(json.dumps(steps) + "\n")
    print("written:", sys.argv[1])
