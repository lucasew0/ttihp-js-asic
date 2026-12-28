"""python cable/study.py [--count N] [--seed S] [--jobs J] [--what plug,pull,cut] [--without IDEA]       cables that nobody has looked at before

  plug    four wires in any order, up to three of them open, on ground, on the supply or touching a neighbour, each with its own speed, some with
          spikes, two crystals up to 200 ppm apart: every message must arrive once, whole and in order, both ways
  pull    a cable with at least one good wire is changed while both talk: wires are pulled, plugged in elsewhere, put on ground; at times
          none is left. Still nothing may be lost, doubled or out of order
  cut     four good wires, and in the middle of the talk one to three of them are cut for good"""

import argparse
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from link import OPEN, Link, Talk  # noqa: E402


WITHOUT = {                                                     # controls: the same program without one of its ideas
    "return": ("late:   call back\n", "late:   nop\n"),         # a lost message goes to another wire
    "check": ("bne  leave\n        call free\n", "nop\n        call free\n"),
    "twin": ("sub  r1, r6\n        bne  leave\n", "nop\n        nop\n"),            # two pins on one wire: only one answers
    "quiet": ("cmpi r1, QUIET\n        bne  again\n", "nop\n        nop\n"),        # ask only on a wire that is quiet and high
}


def draw(r):
    """(net of A's pins, of B's, stuck, what it is, good wires)"""
    order = r.sample(range(4), 4)
    net_a, net_b, stuck, kinds = [0, 1, 2, 3], [order.index(i) for i in range(4)], 0, []
    bad = r.sample(range(4), r.choice((0, 1, 1, 2, 2, 3)))
    good = [n for n in range(4) if n not in bad]
    for n in bad:
        what = r.choice(("open", "ground", "supply", "touches"))
        kinds.append(what)
        if what == "open":
            net_a[n] = OPEN
        elif what == "touches":                                 # lies on a good wire at both ends
            m = r.choice(good)
            net_a[n], net_b[net_b.index(n)] = m, m
        else:
            stuck |= (1 if what == "ground" else 2) << 2 * n
    return net_a, net_b, stuck, kinds, good


def plug(r, without=None):
    net_a, net_b, stuck, kinds, good = draw(r)
    rate = [min(255, int(4 * 2 ** (6 * r.random()))) for _ in range(4)]
    link = Link(net_a, net_b, rate, ppm=r.choice((0, r.uniform(0, 200))), change=(WITHOUT[without],) if without else ())
    link.sim.stuck = stuck
    if r.random() < 0.5:
        n = r.choice(good)
        link.sim.noise, link.sim.spike = r.randrange(1, 4) << 4 * n, r.randrange(2, 25)
        kinds.append("spikes")
    return link, kinds, good, rate


def one(job):
    what, seed, without = job
    r = random.Random(f"{what}{seed}")
    if what == "plug":
        link, kinds, good, rate = plug(r, without)
        t = Talk(link, r.random())
        first = None
        for _ in range(12):
            t.go(100_000)
            if first is None and all(t.right()[1]):
                first = link.n - link.start
        words, right = t.right()[1], t.finish()
        return what, seed, right, dict(kinds=kinds, good=good, rate=rate, first=first, words=words, speeds=link.a.speeds(), fights=link.sim.fights)
    if what == "cut":
        link = Link(rate=[r.randrange(20, 256) for _ in range(4)], ppm=r.uniform(0, 200), change=(WITHOUT[without],) if without else ())
        t, left = Talk(link, r.random()), [0, 1, 2, 3]
        t.go(400_000)
        for n in r.sample(range(4), r.randrange(1, 4)):
            t.go(r.randrange(20_000, 60_000))
            left[n] = OPEN
            link.plug(left, (0, 1, 2, 3))
        t.go(100_000)
        return what, seed, t.finish(), dict(left=left, words=t.right()[1], fights=link.sim.fights)
    link, kinds, good, rate = plug(r, without)
    t, log = Talk(link, r.random()), []
    for _ in range(6):
        t.go(r.randrange(20_000, 300_000))
        if r.random() < 0.15:
            net_a, net_b, stuck, log_ = [OPEN] * 4, [OPEN] * 4, 0, "nothing"
        else:
            net_a, net_b, stuck, log_, _ = draw(r)
        link.plug(net_a, net_b)
        link.sim.stuck = stuck
        log.append(log_)
    link.plug((0, 1, 2, 3), r.sample(range(4), 4))
    link.sim.stuck = 0
    before = t.right()[1]
    t.go(400_000)
    after = t.right()[1]
    return what, seed, t.finish() and all(b > a for a, b in zip(before, after)), dict(log=log, words=after, fights=link.sim.fights)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--without", choices=WITHOUT)
    ap.add_argument("--what", default="plug,pull,cut")
    a = ap.parse_args()
    out = {}
    with multiprocessing.Pool(a.jobs) as pool:
        for what, seed, right, more in pool.imap_unordered(one, [(w, a.seed + i, a.without) for w in a.what.split(",") for i in range(a.count)]):
            out.setdefault(what, []).append((right, more))
            if not right and not a.without:
                print("WRONG", what, seed, more, flush=True)
    for what, runs in sorted(out.items()):
        print(f"{what}: {sum(r for r, _ in runs)} of {len(runs)} right, {sum(sum(m['words']) for _, m in runs)} words")
        print(f"  two outputs against each other in {sum(m['fights'] > 0 for _, m in runs)} runs")
        first = sorted(m["first"] or 10 ** 9 for _, m in runs if "first" in m)
        if first:
            print(f"  first words both ways after {first[0] / 60e3:.1f} to {first[-1] / 60e3:.1f} ms, half of them after {first[len(first) // 2] / 60e3:.1f}")


if __name__ == "__main__":
    main()
