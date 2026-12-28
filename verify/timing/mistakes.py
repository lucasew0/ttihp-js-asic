"""python verify/timing/mistakes.py [--each N] [--first S]: who notices a wrong delay, the checker or a test with sigrok?

One number of a program (a delay or a counter) is changed at random. The checker has its rules, sigrok reads one run with random data."""

import argparse
import multiprocessing
import random
import re
import signal
import time

import rules
from bench import Bench  # noqa: E402  (rules.py sets the path)
import run  # noqa: E402

NAMES = [n for n, (where, *_) in rules.RULES.items() if where == "heldout"]


def wrong(text, r):
    spots = [m for m in re.finditer(r"\[(\d)\]|ld [xy] (\d+)", text)]
    m = r.choice(spots)
    k = 1 if m.group(1) else 2
    old, top = int(m.group(k)), 7 if k == 1 else 255
    step = [d for d in (-4, -3, -2, -1, 1, 2, 3, 4) if 0 <= old + d <= top]
    new = old + r.choice(step)
    return text[:m.start(k)] + str(new) + text[m.end(k):], f"{m.group(0)} to {new}"


def alone(rows):
    """What goes wrong without anyone being late."""
    return {(what, k) for what, v, _, bad, _ in rows for k in bad if not k[1] & 3} | {(what, 0) for what, v, *_ in rows if v == "too big"}


def one(job):
    name, seed = job
    make = rules.program(name)
    text, what = wrong(make.text, random.Random(f"mistake {name} {seed}"))
    t = time.time()
    checker = bool(alone(rules.verdicts(name, make, text)) - alone(rules.verdicts(name, make)))
    t = time.time() - t
    real = Bench.engine

    def engine(self, e, old, *a, **k):
        real(self, e, text if old == make.text else old, *a, **k)
    Bench.engine = engine

    def late(*_):
        raise TimeoutError                                      # a run that hangs is noticed too
    signal.signal(signal.SIGALRM, late)
    signal.alarm(120)
    try:
        sigrok = bool(run.one((name.split()[0], seed, False, 0))[-1])
    except TimeoutError:
        sigrok = True
    finally:
        signal.alarm(0)
        Bench.engine = real
    return name, seed, what, checker, sigrok, t


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--each", type=int, default=10)
    a.add_argument("--first", type=int, default=0)
    a = a.parse_args()
    with multiprocessing.Pool(4) as p:
        rows = []
        for r in p.imap_unordered(one, [(n, s) for s in range(a.first, a.first + a.each) for n in NAMES]):
            rows.append(r)
            print("#", *r[:5], f"{r[5]:.1f}", flush=True)
    for n in NAMES:
        mine = [r for r in rows if r[0] == n]
        print(f"{n:14}", *(f"{k} {sum((r[3], r[4]) == v for r in mine):2} " for k, v in
                           (("both", (1, 1)), ("checker only", (1, 0)), ("sigrok only", (0, 1)), ("neither", (0, 0)))),
              " | sigrok only:", "; ".join(r[2] for r in mine if (r[3], r[4]) == (0, 1)))
    print("all", len(rows), *(f"{k} {sum((r[3], r[4]) == v for r in rows)}," for k, v in
                              (("both", (1, 1)), ("checker only", (1, 0)), ("sigrok only", (0, 1)), ("neither", (0, 0)))),
          f"checker {sum(r[5] for r in rows) / len(rows):.1f} s each")
