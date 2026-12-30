"""python habits/fresh.py typist|adapter SEED 4: which decisions does a program take for the first time when the devices are fresh?

Learns from the devices of the tests, then plays fresh ones at every moment. Data are always new, so only the way through the program counts: places, jumps, and
which decision follows which. Every line is a situation that no test has shown before; all of them can be read in a few minutes."""

import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
which = sys.argv[1]
sys.path[:0] = [os.path.join(HERE, "..", which), os.path.join(HERE, "..")]

from habits import watch  # noqa: E402

watch.start()
WAY = ("reached", "jump", "order")


def typist_run(seed, i):
    import moment
    _, out = moment.sweep(seed, i, step=1500)
    return len(out), sum(bool(x[3]) for x in out)


def adapter_run(seed, i):
    import trials
    _, wrong, n, _ = trials.trial("moment", seed, i)
    return n, wrong


run = globals()[which + "_run"]


def names():
    module = __import__(which)
    words, labels = module.image(1, True)[:2] if which == "typist" else module.image()[:2]
    start = words[0] & 511
    if which == "typist" and not isinstance(labels, dict):
        return lambda i: f"{i}"
    at = sorted((v - start, k) for k, v in labels.items() if v >= start)
    return lambda i: "{}+{}".format(*[(k, i - v) for v, k in at if v <= i][-1])


if __name__ == "__main__":
    seed, n, learn = sys.argv[2], int(sys.argv[3]), int((sys.argv + [6])[4])
    known = ({}, {})
    for i in range(learn):
        k = len(watch.boards)
        print("test", i, run({"typist": "typist"}.get(which, which), i), flush=True)
        watch.merge(known, watch.boards[k][1].habits())
    first, places = watch.Library.__init__, defaultdict(Counter)

    def knows(self, *a):
        first(self, *a)
        self.know(known)
    watch.Library.__init__ = knows
    for i in range(n):
        k = len(watch.boards)
        print("fresh", i, run(seed, i), flush=True)
        for _, place, kind, value, other in watch.boards[k][1].alarms():
            if kind in WAY:
                places[kind, place, value, other][i] += 1
    try:
        name = names()
    except Exception as e:                                      # (the list is worth more than the names)
        print(e)
        name = str
    for (kind, place, value, other), c in sorted(places.items(), key=lambda x: x[0][1]):
        text = {"reached": "is reached", "jump": "jumps" if value else "does not jump",
                "order": f"{'jumps' if value & 1 else 'goes on'} after {name(other >> 1)} {'jumped' if other & 1 else 'went on'}"}[kind]
        print(f"{name(place):12} {text}, for the first time ({len(c)} of {n} devices)")
