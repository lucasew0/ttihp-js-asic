"""python paths/study.py [--count N] [--seed S] [--jobs J]          random cables as in cable/study.py, with the model beside the chips
   python paths/study.py --nops [--part 0/4]                       leave out one instruction after the other: who notices, the model or the hosts?

  noisy  so many spikes that a wire has to find its speed again and again
  steered   the bench loses just those frames that lead to a place where the rules of a wire's speed once were wrong
  busy   the host of one end does not read for a while, so that the other end runs out of room"""

import argparse
import collections
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../cable")]

import follow  # noqa: E402  (first: it sets the paths)
import importlib.util  # noqa: E402
from link import OPEN, Talk  # noqa: E402
from rules import Model, walk  # noqa: E402

spec = importlib.util.spec_from_file_location("cable_study", os.path.join(HERE, "../cable/study.py"))
cables = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cables)


class Kept(follow.Watched):
    """Remembers the last one made, and with `calm` an objection is noted instead of raised"""
    made, calm = None, False

    def __init__(self, *args, **k):
        self.objection = None
        super().__init__(*args, **k)
        Kept.made = self

    def mark(self, *args):
        try:
            super().mark(*args)
        except follow.Objection as e:
            if not self.calm:
                raise
            self.objection, self.on = str(e), False


cables.Link = Kept


def busy(seed):
    """The hosts read only now and then"""
    r = random.Random(f"busy{seed}")
    link = Kept(rate=[r.randrange(10, 256) for _ in range(4)], ppm=r.uniform(0, 200))
    t = Talk(link, r.random())
    t.go(300_000)
    for _ in range(6):
        deaf, end = r.choice(("a", "b", "ab")), link.n + r.randrange(20_000, 200_000)
        while link.n < end:
            for n in "ab":
                e, m = getattr(link, n), t.rng[n].getrandbits(32)
                if e.say(m >> 16, m & 0xFFFF):
                    t.sent[n] += [m >> 16, m & 0xFFFF]
                if n not in deaf:
                    t.got[n] += e.heard()
            if r.random() < 0.05:
                n = r.randrange(4)
                link.plug([OPEN if i == n else i for i in range(4)], (0, 1, 2, 3))
        link.plug((0, 1, 2, 3), (0, 1, 2, 3))
        t.go(50_000)
    return t.finish()


class Steered(Kept):
    """One wire, and the bench loses the frames it wants: at speed 2 every fourth question, and then the very one that says "slower" (the way `speeds.py`
    has found). After that nothing is lost any more"""
    asked, path, sent = 0, "drops", False

    def mark(self, chip, name, pin):
        super().mark(chip, name, pin)
        if chip == "a" and pin == 0:
            if name == "late":
                self.plug((0, OPEN, OPEN, OPEN), (0, OPEN, OPEN, OPEN))
            elif name == "send" and self.path != "clear" and self.sim.div_a & 255 == 2:
                self.asked += 1
            elif name == "served" and self.path != "clear" and self.asked and self.sent:
                slower = self.last["a"][32] >> 13 & 1
                if slower or self.asked % 4 == 0:
                    self.plug((OPEN,) * 4, (0, OPEN, OPEN, OPEN))
                if slower:
                    self.path = "clear"
            self.sent = name == "send"


def steered(seed, without=None):
    link = Steered((0, OPEN, OPEN, OPEN), (0, OPEN, OPEN, OPEN), change=(cables.WITHOUT[without],) if without else ())
    t = Talk(link, seed)
    t.go(1_500_000)
    assert link.path == "clear", "never came to that place"
    return t.finish()


def noisy(seed, without=None):
    r = random.Random(f"noisy{seed}")
    link = Kept(rate=[r.randrange(60, 256) for _ in range(4)], ppm=r.uniform(0, 200), change=(cables.WITHOUT[without],) if without else ())
    link.sim.noise, link.sim.spike = sum(r.randrange(3, 7) << 4 * n for n in range(4)), r.randrange(4, 30)
    t = Talk(link, r.random())
    t.go(1_500_000)
    link.sim.noise = 0
    return t.finish()


FIRST = "bcc  top                        ; as fast as it may be, or a \"slower\" got lost", "beq  top"
cables.WITHOUT["ceiling"] = FIRST                               # the program as it was published with patch 54


def one(job):
    what, seed, without = job
    Kept.calm = False
    try:
        right = busy(seed) if what == "busy" else noisy(seed, without) if what == "noisy" else steered(seed, without) if what == "steered" else cables.one((what, seed, without))[2]
        verdict = "right" if right else "WRONG for the host only"
    except follow.Objection as e:
        verdict = str(e)
    link = Kept.made
    return what, seed, verdict, link.serves, [d.met for d in link.ways], max(d.most for d in link.ways)


def nop(job):
    """(address, the model's objection or None, what the hosts got: all, only a part in the end, or something wrong)"""
    at, seed = job
    Kept.calm = True
    r = random.Random(f"nop{seed}")
    link = Kept(rate=[r.randrange(30, 256) for _ in range(4)], ppm=100, nop=at)
    t = Talk(link, r.random())
    t.go(250_000)
    for net_a, net_b in (((0, 1, 2, 2), (0, 1, 2, 2)), ((OPEN, OPEN, 2, OPEN), (3, 0, 2, 1)), ((1, 0, 3, 2), (0, 1, 2, 3))):
        if t.right()[0]:
            link.plug(net_a, net_b)
            t.go(150_000)
    before, done = None, False
    while not done and t.right()[0] and t.right()[1] != before:                # as long as something still comes
        before, done = t.right()[1], t.finish(150_000)
    return at, link.objection, "right" if done else "wait" if t.right()[0] else "SPOILED"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--what", default="plug,pull,cut,busy,noisy,steered")
    ap.add_argument("--without", choices=cables.WITHOUT)
    ap.add_argument("--nops", action="store_true")
    ap.add_argument("--part", default="0/1")
    a = ap.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        if a.nops:
            i, n = map(int, a.part.split("/"))
            places = follow.places()
            for at, objection, right in pool.imap_unordered(nop, [(p, a.seed) for p in sorted(places)[i::n]]):
                print(at, "|", places[at], "|", "hosts " + right, "|", objection, flush=True)
            return
        met, runs, serves, most = [collections.Counter(), collections.Counter()], collections.Counter(), 0, 0
        for what, seed, verdict, n, m, wide in pool.imap_unordered(one, [(w, a.seed + i, a.without) for i in range(a.count) for w in a.what.split(",")]):
            runs[what, verdict == "right"] += 1
            serves, most = serves + n, max(most, wide)
            for x, y in zip(met, m):
                x.update(y)
            if verdict != "right":
                print(what, seed, verdict, flush=True)
    print(dict(runs), f"{serves:,} visits to a wire, {sum(map(sum, (m.values() for m in met))):,} steps, at most {most} states open")
    for who, m in zip(("ask", "answer"), met):
        kinds = collections.Counter()
        walk(Model(who), kinds=kinds)
        print(f"messages of the {who}ing end: {sum(k in m for k in kinds)} of {len(kinds)} kinds of steps met")
        for k in sorted(set(kinds) | set(m)):
            print(f"  {m[k]:7} {k}" + ("" if k in kinds else "   (NOT IN THE MODEL)"))


if __name__ == "__main__":
    main()
