"""python never/study.py [--links N] [--words W] [--jobs J] [--seed S] [--what clean,noise,cut,key]     two chips on three wires

  clean   both have words for each other. All of them must arrive, once and in order, and an independent reader must find in every slot the real
          message and the false one exactly as the key says, to the clock
  noise   the wires are disturbed for 0.2 to 20 us in every third slot; still every word once and in order
  cut     both wires open for a while. The words must go on afterwards; how long does it take?
  key     one bit of the slave's key is different: nothing may arrive"""

import argparse
import collections
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from link import SLOT, Link, fmt, split  # noqa: E402


class Talk:
    def __init__(self, seed, words, ppm=None, **k):
        self.r = r = random.Random(seed)
        self.keys = [[r.getrandbits(16) for _ in range(4)] for _ in range(2)]
        self.first = (r.getrandbits(14) << 16 | r.getrandbits(16)) & ~1
        if seed % 4 == 0:                                       # the low half of the slot number runs over
            self.first = self.first & ~0xFFFF | 0xFFF0
        self.ppm = r.uniform(-200, 200) if ppm is None else ppm         # two crystals of 100 ppm
        self.link = Link(self.keys, slot=self.first, ahead=2 * r.randrange(1, 5), ppm=self.ppm, **k)
        self.lists = [[r.getrandbits(16) for _ in range(words)] for _ in range(2)]
        self.given, self.got = [0, 0], [[], []]

    def slot(self):
        l = self.link
        l.run(SLOT)
        for i, end in enumerate((l.a, l.b)):
            if self.given[i] < len(self.lists[i]) and end.say(self.lists[i][self.given[i]]):
                self.given[i] += 1
            self.got[i] += end.heard()

    def right(self):
        """All arrived, once and in order"""
        return self.got == self.lists[::-1]

    def so_far(self):
        return all(g == w[:len(g)] for g, w in zip(self.got, self.lists[::-1]))

    def until(self, limit):
        for n in range(limit):
            if self.right():
                return n
            self.slot()
        return None


def judge(talk):
    """(slots, messages exactly as they should be, complaints, formats seen)"""
    key, marks = fmt.Key(*talk.keys), split(talk.link.wave, talk.link.begin)
    slots, right, wrong, seen = 0, 0, [], collections.Counter()
    for t, wave in marks[:-1]:
        n = talk.first + round((t - marks[0][0]) / SLOT)
        real, false = [fmt.judge(f, wave, t, slack=n & 1) for f in key.formats(n)]          # the slave has a clock of its own
        slots += 1
        if isinstance(real, str) or isinstance(false, str):
            wrong.append((n, real, false))
            continue
        header, word = key.open(n, real) or (99, 0)
        if header > 7 or header & 1 and word not in talk.lists[n & 1]:
            wrong.append((n, "header and word", header, word))
        elif false != key.noise(n, real):
            wrong.append((n, "noise", false))
        else:
            right += 2
            seen.update(key.formats(n))
    return slots, right, wrong, seen


def one(job, ppm=None):
    what, seed, words = job
    if what == "clean":
        t = Talk(seed, words, ppm)
        took = t.until(4 * words + 40)
        return what, seed, took is not None and not t.link.fights, took, judge(t)
    if what == "key":
        t = Talk(seed, 4)
        other = [list(k) for k in t.keys]
        other[seed % 2][t.r.randrange(4)] ^= 1 << t.r.randrange(16)
        t.link = Link(t.keys, other, slot=t.first, ahead=4, ppm=t.ppm)
        for _ in range(60):
            t.slot()
        return what, seed, t.got == [[], []] and t.link.b.var("CAMP") == 1, 60, None
    t = Talk(seed, words, ppm)
    r, hit = t.r, {}
    if what == "noise":
        for k in range(12, 40 * words, 3):                      # one slot of three, while something is on the wires
            at = t.link.begin + int((k + 1) * SLOT + r.uniform(400, 3000))
            wire, stop = r.randrange(1, 8), at + r.randrange(12, 1200)
            for n in range(at, stop):
                hit[n] = wire
        level = {}

        def between(n, v):
            if n in hit:
                v ^= hit[n] & level.setdefault(n >> 3, r.randrange(8))
            return v, v
        t.link.between = between
        took = t.until(12 * words + 40)
        return what, seed, took is not None, took, None
    t.link.between = lambda n, v: (7, 7) if start <= n < stop else (v, v)
    length = [10, 60, 100, 300, 1000][seed % 5]
    start = t.link.n + 14 * SLOT
    stop = start + length * SLOT
    while t.link.n < stop:
        t.slot()
    before = [len(g) for g in t.got]
    ok = t.so_far()
    took = None
    for n in range(400):
        t.slot()
        if all(len(g) > b + 1 for g, b in zip(t.got, before)):
            took = n
            break
    return what, seed, ok and t.so_far() and took is not None and took <= (5 if length <= 60 else 40), took, length      # 64 slots are bridged


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--links", type=int, default=20)
    ap.add_argument("--words", type=int, default=40)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--what", default="clean,noise,key")
    a = ap.parse_args()
    jobs = [(w, a.seed + i, a.words) for w in a.what.split(",") for i in range(a.links)]
    good, slots, right, wrong, seen, took = collections.Counter(), 0, 0, [], collections.Counter(), collections.defaultdict(list)
    with multiprocessing.Pool(a.jobs) as p:
        for what, seed, ok, n, more in p.imap_unordered(one, jobs):
            good[what] += ok
            if not ok:
                print("NOT RIGHT:", what, seed, n, str(more)[:300])
            if what == "clean":
                slots, right, wrong, seen = slots + more[0], right + more[1], wrong + more[2], seen + more[3]
            took[what, more if what == "cut" else 0].append(n)
    for what in a.what.split(","):
        print(f"{what}: {good[what]} of {a.links} links right")
    if slots:
        print(f"{slots} slots, {right} of {2 * slots} messages exact for the independent reader, {len(seen)} different formats", wrong[:3])
    for (what, length), n in sorted(took.items()):
        if what in ("cut", "noise") and None not in n:
            print(what, f"{length} slots" if length else "", "slots needed", min(n), "to", max(n))


if __name__ == "__main__":
    main()
