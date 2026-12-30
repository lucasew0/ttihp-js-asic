"""Eight chips with eight made-up devices on one wire, a ninth chip listens.

  python shout/party.py whole SEED 0 4       everything on the Verilog, random moments (two minutes each)
  python shout/party.py worst SEED 0 40      the collector on the Verilog, the shouts by formula (the tests compare it with the chip): all others
                                             begin at the meanest moments, so that one shout of eight is left
  python shout/party.py seven SEED 0 40      control: the same with seven shouts of every message
  python shout/party.py same SEED 0 40       control: eight shouts, but everybody pauses equally long

The senders can't hear, so each can be simulated alone and the wire put together afterwards."""

import os
import random
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "../hear")]
from shout import BITS, CELL, COPIES, Collector, Sender, packet, pause  # isort: skip  (first: it sets the paths)
from hear import check
from lesson import Lesson
from lib.board import CLOCK_NS
from made_up import Protocol
from periods import find, worst

PPM = 1000
ROUNDS = [pause(x)[1] for x in find(8, PPM)]
SLOW = 60 / CLOCK_NS                            # the pull-up takes up to 60 ns


def talker(seed, i, shortest=(40, 4000)):
    """The i-th made-up protocol in which the device talks and of which the proof (hear/) does not say that it can be misheard"""
    k = 16 * (i // 7) + i % 7
    while True:
        p = Protocol(seed, k, shortest)
        lesson = Lesson(p)
        if check(p, lesson, limit=5).word != "refuted":
            return p, lesson
        seed += "+"


def shout(words, t, stretch=1.0, slow=0.0):
    """When the wire is held down for one packet that begins at t"""
    out = []
    for k in range(BITS):
        a = t + 4 * CELL * k * stretch
        out.append((a, a + CELL * (1 if words[k // 16] >> 15 - k % 16 & 1 else 2) * stretch + slow))
    return out


def wire(held):
    """[(clock at which the chip sees it, level)] of a wire that goes up only when nobody holds it down"""
    out, end = [], None
    for a, b in sorted(held):
        if end is None or a > end:
            if end is not None:
                out.append((int(end) + 1, 1))
            out.append((int(a) + 1, 0))
            end = b
        end = max(end, b)
    return out + [(int(end) + 1, 1)]


def whole(seed, i, messages=2, chip=None):
    """-> (messages right, messages said, how many came twice, wrong or from nobody)"""
    r = random.Random(f"party/{seed}/{i}")
    k = dict(chip=chip) if chip else {}
    held, said, rounds = [], {}, r.sample(ROUNDS, 8)
    for who, t in enumerate(rounds):
        p, lesson = talker(seed, 8 * i + who)
        s = Sender(who, t, lesson, **k)
        assert s.period == t
        plan, at, stretch = [], r.uniform(100, 5e5), 1 + r.uniform(-PPM, PPM) * 1e-6
        for n in range(messages):
            m = p.message(r)
            wave = [(at + max(0, x) / CLOCK_NS, v) for x, v in p.wave(m, r)]
            plan += wave
            said[who, n + 1] = lesson, m
            at = wave[-1][0] + 20 * p.period / CLOCK_NS + (COPIES + 1) * t + r.uniform(0, 3e5)
        begin, slow = r.uniform(0, 4e5), r.uniform(0, SLOW)
        edges = s.run(plan, int(at))
        held += [(begin + a * stretch, begin + b * stretch + slow) for (a, down), (b, _) in zip(edges, edges[1:]) if down]
    c = Collector(**k)
    edges, got, wrong = [(t + c.n + 300, v) for t, v in wire(held)], {}, 0
    c.play(edges)
    while c.n < edges[-1][0] + 60000:
        c.clock(50000)
        for who, n, ws in c.news():
            key = who, n
            if key in got or key not in said:
                wrong += 1
                continue
            lesson, m = said[key]
            got[key] = lesson.got(ws[:lesson.p.count]) == m
            wrong += not got[key]
    return sum(got.values()), len(said), wrong


def mean(seed, i, copies=COPIES, rounds=ROUNDS, chip=None):
    """One device says something new, the others go on; -> (did it arrive, how many of its shouts did)"""
    r = random.Random(f"mean/{seed}/{i}")
    rounds = r.sample(rounds, 8)
    who = r.randrange(8)
    drift = [1 + r.uniform(-PPM, PPM) * 1e-6 for _ in rounds]
    begins = worst(rounds, who, copies, r, drift)
    old, held = [packet(k, 7, [r.getrandbits(16) for _ in range(4)]) for k in range(8)], []
    new, end = packet(who, 8, [r.getrandbits(16) for _ in range(4)]), copies * rounds[who] * 1.01
    for k, t in enumerate(rounds):
        at, n, slow = begins[k], 0, r.uniform(0, SLOW)
        while at < end:
            if k != who or n < copies:
                held += shout(new if k == who else old[k], at, drift[k], slow)
            at, n = at + t * drift[k], n + 1
    c = Collector(**(dict(chip=chip) if chip else {}))
    first = int(min(a for a, _ in held))
    c.play([(t - first + c.n + 300, v) for t, v in wire(held)], int(end - first) + c.n + 5000)
    times = c.read(c.names["HEARD"], 16)[who]
    arrived = (who, 8, new[1:5]) in c.news()
    return arrived, times


if __name__ == "__main__":
    kind, seed, a, b = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    if kind == "whole":
        total = [0, 0, 0]
        for i in range(a, b):
            x = whole(seed, i)
            total = [m + n for m, n in zip(total, x)]
            print(i, "%d of %d messages, %d wrong" % x, flush=True)
        print("%d of %d messages, %d wrong or twice" % tuple(total))
    else:
        how = dict(worst={}, seven=dict(copies=7), same=dict(rounds=[ROUNDS[3]] * 8))[kind]
        got = [mean(seed, i, **how) for i in range(a, b)]
        left = [n for _, n in got]
        print(f"{sum(x for x, _ in got)} of {b - a} arrived; shouts of eight that came through: {min(left)} to {max(left)}")
