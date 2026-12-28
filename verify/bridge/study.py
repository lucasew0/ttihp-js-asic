"""python bridge/study.py                    72 pairs of the devices in strangers.py, both ways round, on the chip
python bridge/study.py --loss              the same with every tenth message damaged
python bridge/study.py --drawn 200 20      20 x 20 devices drawn at random instead, from this seed on
python bridge/study.py --control           the plan for a clean line on a bad line; it says the same again when no whole answer comes
python bridge/study.py --spoil 60          60 plans with one change: does the checker know what goes wrong on the chip?"""

import argparse
import os
import random
import sys
from collections import Counter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from bridge.check import check  # noqa: E402
from bridge.drawn import DrawnListener, DrawnTalker  # noqa: E402
from bridge.refine import bridge  # noqa: E402
from bridge.strangers import LISTENERS, TALKERS  # noqa: E402
from bridge.walker import Bridge, TooBig  # noqa: E402


def drawn(kind, seed):
    return (DrawnTalker if kind == "T" else DrawnListener)(random.Random(f"{kind}{seed}"))


def pair(job):
    kind, i, j, loss, limit, count, serial = job
    t, l = (drawn("T", i), drawn("L", j)) if kind else (TALKERS[i], LISTENERS[j])
    tab, rounds, _ = bridge(t, l, loss > 0, limit, names=(f"T{kind}{i}", f"L{kind}{j}"))
    if not isinstance(tab, list):
        return job, "there is none" if tab is None else "not decided", "", rounds
    _, why = check(tab, t, l, loss > 0)
    try:
        chip = Bridge(tab, t, l, 7 * i + j, loss=loss, serial_talker=serial).run(count) or "right"
    except TooBig:
        chip = "does not fit"
    return job, why or "right", chip, rounds


def control(job):
    i, j = job
    t, l = TALKERS[i], LISTENERS[j]
    safe = isinstance(bridge(t, l, True)[0], list)
    tab = [(act, {**row, ("LOST",): s}) for s, (act, row) in enumerate(bridge(t, l, False)[0])]
    return safe, (Bridge(tab, t, l, 50 * i + j, loss=0.1, serial_talker=(i + j) % 2).run(40, 500_000) or "right").split(" ")[0]


def spoiled(n):
    """(what the checker says, what the chip does) for a plan with one change, None if it can't be changed that way"""
    rng = random.Random(n)
    t, l = TALKERS[rng.choice((1, 2, 4, 5))], LISTENERS[rng.choice((1, 3, 4, 5, 6, 7, 8))]
    tab = [(a, dict(r)) for a, r in bridge(t, l, True)[0]]
    s = rng.randrange(len(tab))
    if rng.random() < .3:
        others = [a for a, r in tab if set(r) == set(tab[s][1]) and a != tab[s][0]]
        if not others:
            return None
        tab[s] = rng.choice(others), tab[s][1]
    else:
        k = rng.choice(list(tab[s][1]))
        tab[s][1][k] = rng.choice([x for x in range(len(tab)) if x != tab[s][1][k]])
    says = "wrong" if check(tab, t, l, True)[1] else "right"
    try:
        return says, "wrong" if Bridge(tab, t, l, n, loss=0.15, serial_talker=n % 2).run(30, 2_000_000) else "right"
    except TooBig:
        return None


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("--loss", action="store_true")
    p.add_argument("--drawn", nargs=2, type=int)
    p.add_argument("--limit", type=int, default=6000)
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--control", action="store_true")
    p.add_argument("--spoil", type=int)
    p.add_argument("--jobs", type=int, default=os.cpu_count())
    a = p.parse_args()
    with Pool(a.jobs) as pool:
        if a.control:
            print(Counter(("a safe plan exists" if s else "none exists", w) for s, w in pool.map(control, [(i, j) for i in range(8) for j in range(9)], 1)))
        elif a.spoil:
            print("(checker, chip):", Counter(pool.map(spoiled, range(a.spoil), 1)))
        else:
            loss = 0.1 if a.loss else 0
            if a.drawn:
                first, n = a.drawn
                jobs = [(1, i, j, loss, a.limit, a.count, (i + j) % 2) for i in range(first, first + n) for j in range(first, first + n)]
            else:
                jobs = [(0, i, j, loss, a.limit, a.count, s) for i in range(len(TALKERS)) for j in range(len(LISTENERS)) for s in (0, 1)]
            rows = pool.map(pair, jobs, len(LISTENERS))
            print("the checker, every situation:", Counter(r[1] for r in rows))
            print("the chip:", Counter(r[2] for r in rows), "learned again:", sum(r[3] > 1 for r in rows))


if __name__ == "__main__":
    main()
