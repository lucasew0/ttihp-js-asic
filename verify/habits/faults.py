"""python habits/faults.py SEED 0 20: does the first broken habit lead to a planted mistake?

One instruction of the USB adapter (adapter/adapter.py) is changed at random. Then the device talks at many moments while the computer reads, writes or asks.
If some of the runs are right and some are wrong, the right ones teach what this program always does, and in the wrong ones we write down what is new, in the
order in which it happens. The right program is never used. How many instructions does one have to read, from the top of the list, until one of them is not more
than three places away from the mistake? For comparison: the usual way that only counts which places the wrong runs went through (Ochiai), and pure chance."""

import math
import os
import pickle
import random
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../adapter"), os.path.join(HERE, "..")]

from habits import watch  # noqa: E402

watch.start()

import adapter  # noqa: E402
from desk import Desk, Session, Trouble, need, partner  # noqa: E402
from trials import back, device, keep  # noqa: E402

WORDS, NAMES, _ = adapter.image()
FIRST = NAMES["packet"]
NEAR = 3


def plant(r):
    """(place, what, new word): one mistake as a tired person makes it"""
    while True:
        at = r.randrange(FIRST, len(WORDS))
        w = WORDS[at]
        op, kind = w >> 12, r.choice(("register", "number", "condition", "missing", "source", "other"))
        new = {"register": w ^ (1 << r.randrange(9, 12)), "number": w & 0xFF00 | (w + r.choice((-1, 1))) & 0xFF, "condition": w ^ 0x100, "missing": 0xF000,
               "source": w ^ (1 << r.randrange(6, 9)), "other": w & 0x0FFF | r.randrange(16) << 12}[kind]
        fits = {"register": op not in (8, 10, 11, 15), "number": op in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13), "condition": op == 8 and w >> 8 & 15, "missing": True,
                "source": op in (0, 1, 4, 5), "other": op not in (8, 9, 10)}[kind]
        if fits and new != w and at not in (NAMES[n] for n in ("busy", "parts", "part1", "listen")):
            return at, kind, new


class Runs:
    """The same runs, as often as we like: a device that talks twice while the computer does something"""

    def __init__(self, seed, mistake=None, n=60, program=adapter.PROGRAM, p=None):
        self.d = d = Desk(program, seed=f"faults/{seed}")
        self.eye = watch.boards[-1][1]
        if mistake:
            d.b.write(mistake[0] + adapter.R.SRAM_BASE, [mistake[2]])
        d.plug_in()
        r = random.Random(f"faults/{seed}")
        self.s = s = Session(d, p or device("moment", "habits", r.randrange(1000)))
        self.now, self.mail, self.plans = keep(d), dict(vars(s.mail)), []
        for _ in range(n):
            self.plans.append((r.choice("words frame read asks".split()), r.uniform(-20_000, 450_000), r.random()))

    def one(self, what, t, seed):
        """None or what is wrong"""
        d, s, r = self.d, self.s, random.Random(seed)
        back(d, self.now)
        d.lose, d.r = 0, random.Random(seed)
        vars(s.mail).update(self.mail, parts=[])
        self.eye.clear()
        self.eye.alarms()
        got = []

        def ask():
            x = d.ask()
            if x:
                got.append(x)
        try:
            d.wait(30)
            m1, m2 = s.p.message(r), s.p.message(r)
            over = s.device(m1, r, d.b.ns + 20_000 + max(t, -15_000))
            over = s.device(m2, r, over + s.pause)
            if what == "words":
                d.write_report(adapter.reports([adapter.NOTHING] * 2)[0])
            elif what == "read":
                need(d.read(partner.descriptor(1, 18)) == adapter.DEVICE_DESC, "descriptor")
            for rest in (0, 8, 0, 3):
                d.idle_pulse(rest)
                ask()
                d.wait(10)
            d.b.clock(max(0, int((over + 100_000 - d.b.ns) * 0.06)))
            for _ in range(8):
                ask()
            heard = s.heard(got)
            need(heard == [m1, m2], f"heard {len(heard)}")
        except (Trouble, AssertionError, IndexError) as e:
            return str(e)[:60] or "USB"


def explain(runs):
    """(right runs, wrong runs, what the right ones do, for each wrong one what is new in it, in the order of time)"""
    good, bad, known = [], [], ({}, {})
    for plan in runs.plans:
        wrong = runs.one(*plan)
        h = runs.eye.habits()
        (bad if wrong else good).append((h, plan))
        if not wrong:
            watch.merge(known, h)
    runs.eye.know(known)
    alarms = []
    for _, plan in bad:
        runs.one(*plan)
        alarms.append(runs.eye.alarms())
    return good, bad, known, alarms


def ochiai(good, bad):
    """{place: suspicion}, from nothing but where the runs came through"""
    f, p = Counter(i for h in bad for i in h[0]), Counter(i for h in good for i in h[0])
    return {i: f[i] / math.sqrt(len(bad) * (f[i] + p[i])) for i in {*f, *p}}


def suspects(alarms):
    """{place: suspicion}: in how many wrong runs something new happened there, and how early. Only the way through the program and how long it took: new data are
    everywhere as soon as something is wrong (chosen on the first ten mistakes, seed q1, before the ones that count)"""
    out = defaultdict(float)
    for run in alarms:
        places = list(dict.fromkeys(place for _, place, kind, *_ in run if kind in ("reached", "jump", "order", "late", "wait")))
        for k, place in enumerate(places):
            out[place] += 1 / (k + 1)
    return out


def effort(scores, at, size):
    """How many instructions have to be read until one is near the mistake. Equal ones in random order (the mean), those without a score last"""
    near = lambda i: abs(i - at) <= NEAR
    done = 0
    for s in sorted({*scores.values()} - {0}, reverse=True):
        same = [i for i, x in scores.items() if x == s]
        k = sum(map(near, same))
        if k:
            return done + (len(same) + 1) / (k + 1)
        done += len(same)
    rest = [i for i in range(size) if not scores.get(i)]
    k = sum(map(near, rest))
    return done + (len(rest) + 1) / (k + 1)


def trial(seed, i, n=60):
    """(mistake, right runs, wrong runs, effort with habits, with Ochiai, by chance, the first five suspects) or (mistake, why not)"""
    r = random.Random(f"plant/{seed}/{i}")
    mistake = plant(r)
    del watch.boards[:]
    try:
        runs = Runs(f"{seed}/{i}", mistake, n)
    except (Trouble, AssertionError, IndexError, ValueError) as e:
        return mistake, f"nothing works: {str(e)[:50]}"
    good, bad, _, alarms = explain(runs)
    if not bad or not good:
        return mistake, "always wrong" if bad else "never wrong"
    size, at = len(WORDS) - FIRST, mistake[0] - FIRST
    s = suspects(alarms)
    if 'RAW' in os.environ:
        pickle.dump((mistake, size, at, alarms, [(h[0], h[1]) for h, _ in good], [(h[0], h[1]) for h, _ in bad]), open(f"{os.environ['RAW']}/{seed}_{i}", 'wb'))
    first = sorted(s, key=lambda i: -s[i])[:5]
    return (mistake, len(good), len(bad), effort(s, at, size), effort(ochiai([h for h, _ in good], [h for h, _ in bad]), at, size), effort({}, at, size), first,
            Counter((a[0][1], a[0][2]) for a in alarms if a).most_common(2))


def name(i):
    n, at = max(((n, a) for n, a in NAMES.items() if FIRST <= a <= i + FIRST), key=lambda x: x[1])
    return f"{n}+{i + FIRST - at}"


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        t = trial(seed, i)
        at, kind, new = t[0]
        print(i, name(at - FIRST), kind, f"{WORDS[at]:04x}>{new:04x}:", *([t[1]] if len(t) == 2 else [f"{t[1]} right {t[2]} wrong, read {t[3]:.1f} with habits, {t[4]:.1f} with Ochiai, {t[5]:.1f} by chance; suspects", [name(x) for x in t[6]], t[7]]), flush=True)
