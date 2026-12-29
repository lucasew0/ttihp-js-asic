"""A device that nobody has seen before brings its own driver.

    python demos/3-own-driver/run.py                    96 protocols that chance made up, three messages each
    python demos/3-own-driver/run.py --seed yourname    96 others: any word gives new ones
    python demos/3-own-driver/run.py --tell 5           protocol number 5 in words, its lesson, and what happens
    python demos/3-own-driver/run.py --picture          draw wave.svg again

The programs are in verify/teach: teach.py is what the chip runs, made_up.py makes the protocols up and judges, lesson.py is the work of the device's maker."""

import argparse
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../verify/teach")]
from common import CHIP_COLOR, PEER, SOFT, Picture, Report  # noqa: E402
from plug import CLOCK_NS, Socket, talk, visit  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402

SHORTEST = (40, 4000)                                   # ns: the shortest pulse of a protocol lies between these
KINDS = dict(async_="start and stop bit", nrz="a start bit, then levels", manch="Manchester code", pwm="length of a pulse", ppm="length of a gap",
             sync="data beside a clock", sync2="two data wires beside a clock", reply="a question and an answer")


def words(p):
    way = dict(rx="the device talks", tx="the device listens", both="the device asks and the chip answers")[p.dir]
    return f"{KINDS.get(p.family, KINDS['async_'])}, {p.width} bits a word, {p.count} word{"s" * (p.count > 1)} a message, pulses from {p.pulse:.0f} ns, at rest {'high' if p.idle else 'low'}, {way}"


def one(job):
    seed, i = job
    p, r = Protocol(seed, i, SHORTEST), random.Random(f"messages {seed}/{i}")
    taught = visit(Socket(), p, r)
    q = next(q for q in (Protocol(seed + " other", j, SHORTEST) for j in range(99)) if q.dir == p.dir and q.family == p.family)
    stranger = Socket()                                 # the control: this chip was taught another protocol of the same kind
    visit(stranger, q, r, 1)
    return p, taught, visit(stranger, p, r, 1, teach=False)


def damaged(job):
    seed, i = job
    p, b, r = Protocol(seed, 8 * i, (100, 1000)), Socket(), random.Random(f"damaged {seed}/{i}")
    right = list(Lesson(p).words)
    for _ in range(10):
        wrong = list(right)
        for x in r.sample(range(16 * len(wrong)), r.choice((1, 1, 2, 3))):
            wrong[x // 16] ^= 1 << x % 16
        b.teach(wrong, p.rest)
    return b.learned() == 0 and visit(b, p, r, 1) == [None]


def picture(path):
    p = Protocol("demo", 7, SHORTEST)
    b, r = Socket(), random.Random(4)
    lesson, wire = Lesson(p), []
    device = b.device

    def watch(now):
        device(now)
        if not wire or wire[-1][1] != b.level[0]:
            wire.append((now / 1000, b.level[0]))
    b.device = watch
    b.allowed = 0xE
    b.clock(200)
    start = b.ns / 1000
    b.teach(lesson.words, p.rest)
    end = b.ns / 1000
    since = b.ns
    assert talk(b, p, lesson, r) is None
    before, waves = b.sent(since)
    chip = [(0, before[0] or 0)] + [(t / 1000, v) for t, v in waves[0]]
    s = Picture(800, 330, "A device sends its driver over the wire, and then the chip talks with it")
    s.text(20, 26, "A protocol made up by chance: " + words(p).split(",")[0], 14, weight=600)
    taught = [t for t, _ in wire if t < end - 38]
    s.text(20, 56, f"1. The device's first message is its driver: {len(lesson.words)} words in {taught[-1] - start:.0f} us", 12, PEER, weight=600)
    s.wave(wire, start - 5, taught[-1] + 5, 20, 780, 92, 24, PEER, 0.7)
    s.text(20, 126, f"the first {40} us of it", 11, SOFT)
    s.wave(wire, start - 1, start + 40, 20, 780, 160, 24, PEER)
    ask = [(t, v) for t, v in wire if t > end]
    t0, t1 = ask[0][0] - 1.5 * p.period / 1000, chip[-1][0] + 1.5 * p.period / 1000
    s.text(20, 200, f"2. Then it speaks its own protocol, and the chip answers in it ({t1 - t0:.1f} us)", 12, weight=600)
    s.text(20, 224, "device", 12, PEER)
    s.wave(wire, t0, t1, 80, 780, 232, 24, PEER)
    s.text(20, 268, "chip", 12, CHIP_COLOR)
    s.wave(chip, t0, t1, 80, 780, 276, 24, CHIP_COLOR)
    s.text(20, 312, f"{p.width} bits a word, {p.period:.0f} ns a bit, at rest {'high' if p.idle else 'low'}. Nobody told the chip or its host. Simulated from the chip's Verilog.", 11, SOFT)
    s.save(path)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--seed", default="demo")
    a.add_argument("--count", type=int, default=96)
    a.add_argument("--tell", type=int)
    a.add_argument("--picture", action="store_true")
    a = a.parse_args()
    if a.picture:
        return picture(os.path.join(HERE, "wave.svg"))
    if a.tell is not None:
        p = Protocol(a.seed, a.tell, SHORTEST)
        lesson = Lesson(p)
        print(words(p), "\n\nThe program that the device sends:\n   ", "\n    ".join(lesson.lines))
        print("\nThe lesson, with its settings and check:\n   ", " ".join(f"{w:04x}" for w in lesson.words))
        return print("\nThree messages:", ", ".join("right" if x is None else x for x in one((a.seed, a.tell))[1]))
    Socket()                                            # compiles the chip once, before several processes want it
    r = Report(f"A device that brings its own driver, seed '{a.seed}', in simulation of the Verilog")
    with multiprocessing.Pool() as pool:
        broken = pool.map_async(damaged, [(a.seed, i) for i in range(8)], chunksize=1)
        rows = pool.map(one, [(a.seed, i) for i in range(a.count)], chunksize=1)
        broken = broken.get()
    for family in dict.fromkeys(p.family for p, _, _ in rows):
        part = [x for x in rows if x[0].family == family]
        r.line(sum(not any(t) for _, t, _ in part), len(part), f"protocols: {KINDS.get(family, KINDS['async_'])}")
    for p, t, _ in rows:
        if any(t):
            print(f"       number {p.name.rsplit('/', 1)[1]}: {next(x for x in t if x)}  ({words(p)})")
    known = sum(s == [None] for _, _, s in rows)
    print(f"  control: {known} of {len(rows)} protocols understood when the chip was taught another one of the same kind")
    r.line(sum(broken), len(broken), "devices: ten damaged lessons change nothing, the right one is then understood")
    r.end()


if __name__ == "__main__":
    main()
