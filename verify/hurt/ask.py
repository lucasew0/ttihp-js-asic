"""python hurt/ask.py FILE [ROUNDS]: write the questions of parts.py as a file that any host can put to a real chip.

One line for every check, a list of steps in JSON as in ../silicon/checks.py; a step that reads has a fourth entry, the parts that the answer
depends on. `ask` plays the steps through functions of the host and says which parts are good."""

import json
import sys

import conftest  # noqa: F401
import parts
from checks import Writer, run


class Asker(Writer):
    def transfer(self, data):
        kind = self.kind
        got = super().transfer(data)
        if kind is not None:                                    # also if it needs no part at all
            self.steps[-1][2:] = [bytes(got[4:]).hex(), sorted(kind)]
        return got


def questions(rounds=4, seed="hurt"):
    for n in range(len(list(parts.plan(rounds)))):
        w = Asker()
        parts.go(w, lambda *_: None, seed, rounds, slice(n, n + 1))
        yield [["reset"], *w.steps]


def ask(checks, reset, pins, wait, spi):
    """(good parts, parts under suspicion). `spi(bytes)` returns as many bytes; the others as in ../silicon/checks.py."""
    wrong = []
    for steps in checks:
        wrong += [steps[n][3] for n, _, _ in run([s[:3] for s in steps], reset, pins, wait, spi)]
    return parts.good(wrong)


if __name__ == "__main__":
    with open(sys.argv[1], "w") as f:
        for steps in questions(int(sys.argv[2]) if len(sys.argv) > 2 else 4):
            f.write(json.dumps(steps) + "\n")
    print("written:", sys.argv[1])
