"""How far does it carry?

    python study.py formats [--seed S] [--count N]      made-up protocols, each taught over the wire; the same programs loaded by the host; nothing taught
    python study.py sloppy                              devices whose clock is off by this much while they give the lesson
    python study.py damaged                             bits of the lesson turned over: it must change nothing, and be understood when it is said again
    python study.py hostile                             random lessons with a right checksum: nothing outside engine 1 and its wires may change,
                                                        except in the control, where the firmware lacks one check
    python study.py swapped                             devices pulled at any moment, also in the middle of a lesson, and another one put in"""

import argparse
import multiprocessing
import random
from collections import Counter

from plug import PAUSE, Loaded, R, Socket, talk, visit
from lesson import Lesson, pulses, seal
from made_up import Protocol
from teach import HEAD, MAGIC
from lib.board import CLOCK_NS

SLOW, FAST, EASY = (40, 4000), (20, 150), (100, 4000)    # shortest pulse in ns; the last without those that are too fast for the chip


def outcome(bad):
    return "right" if not any(bad) else "wrong"


def formats(job):
    seed, i, shortest = job
    p = Protocol(seed, i, shortest)
    unknown = Socket()
    out = [outcome(visit(b, p, random.Random(i))) for b in (Socket(), Loaded())]
    other = next(q for q in (Protocol(seed + "other", j, shortest) for j in range(99)) if q.dir == p.dir)
    visit(unknown, other, random.Random(i), 1)
    return p.family, p.dir, *out, outcome(visit(unknown, p, random.Random(i), 1, teach=False))


def sloppy(job):
    seed, i, off = job
    p, b, r = Protocol(seed, i, EASY), Socket(), random.Random(i)
    unit = 200 * (1 + off / 100)
    lesson = Lesson(p)
    edges, end = pulses(lesson.words, unit)
    b.allowed = 0xE
    b.play([(max(0, t + r.uniform(-1, 1) * 0.05 * unit), (v, *p.rest[1:])) for t, v in edges] + [(end, p.rest)])
    b.clock(int(PAUSE / CLOCK_NS))
    return off, "right" if b.learned() and not talk(b, p, lesson, r) else "wrong"


def damaged(job):
    seed, i, turned = job
    r, b = random.Random(f"{seed}/{i}"), Socket()
    p, q = Protocol(seed, i, EASY), Protocol(seed + "q", i, EASY)
    if visit(b, p, r, 1) != [None]:
        return turned, "not even the first"
    words = list(Lesson(q).words)
    for x in r.sample(range(16 * len(words)), turned):
        words[x // 16] ^= 1 << x % 16
    before = b.read(R.eng(1, 1), 10)
    b.teach(words, p.rest)
    if b.learned() != 1 or b.read(R.eng(1, 1), 10) != before:
        return turned, "believed"
    return turned, "refused, and right when said again" if visit(b, q, r, 1) == [None] else "refused, and then deaf"


def state(b):
    """All that the host can read, without engine 1, its pins, and the firmware's own variables and buffer"""
    out = []
    for e in (0, 2, 3):
        out += b.read(R.eng(e, 1), 10) + b.read(R.eng(e, 16), 8)
    for e in (2, 3):
        out += b.read(0x4000 + 0x20 * e, 32)
    pins = [b.read(R.glob(R.G_PINSEL) + i) for i in range(14) if i not in (1, 2, 3, R.uo(1))]
    return out + pins + b.read(R.SRAM_BASE + 6, 400) + b.read(0x8090, 5) + b.read(0x80A0, 5)


def hostile(job):
    seed, i, *weak = job
    r, b = random.Random(f"{seed}/{i}"), Socket(*weak)
    b.allowed = 0xE
    for e in (2, 3):
        b.write(0x4000 + 0x20 * e, [r.getrandbits(16) for _ in range(32)])
    before, bad = state(b), None
    for _ in range(4):
        n = r.randint(1, 32) if r.random() < 0.8 else r.randint(33, 255)       # more than there is room for
        words = [MAGIC << 8 | n] + [r.getrandbits(16) for _ in range(HEAD - 1 + n)]
        if r.random() < 0.5:
            words[2:4] = [r.randint(1, 4), 0]       # fast ones do more in the same time
        known = b.learned()
        b.teach(seal(words), (r.getrandbits(1), r.getrandbits(1), r.getrandbits(1)))
        if b.learned() != known + (n < 33):
            bad = "too long, but taken" if n > 32 else "not taken"
        for _ in range(r.randint(0, 6)):
            if b.read(R.glob(R.MBOX_STAT)) & 7 < 4:
                b.write(R.glob(R.MBOX), [r.getrandbits(16)])
            b.clock(r.randint(1, 2000))
        if r.random() < 0.5:
            b.read(R.glob(R.MBOX), 1)
    if state(b) != before:
        bad = "changed something else"
    if b.foul:
        bad = "drove a pin"
    if bad:
        return "the length is not looked at" if weak else "lessons", bad
    # and is the chip still all right?
    while b.read(R.glob(R.MBOX_STAT)) & 7:          # what the host itself had put in for the bad one goes the way of all words
        b.teach(Lesson(Protocol("drain", 8)).words, (0, 0, 0))
        b.clock(20000)
    p = Protocol(seed, i, EASY)
    if visit(b, p, r, 1) != [None]:
        bad = "no good afterwards"
    return "the length is not looked at" if weak else "lessons", bad or "harmless"


def swapped(job):
    seed, i = job
    r, b, wrong = random.Random(f"{seed}/{i}"), Socket(), 0
    b.allowed = 0xE
    for j in range(5):
        p = Protocol(f"{seed}/{i}", r.randrange(1000), EASY)
        lesson = Lesson(p)
        edges, end = pulses(lesson.words)
        cut = r.uniform(0, 1.5) * end               # pulled in the lesson, or soon after it
        plan = [(t, (v, *p.rest[1:])) for t, v in edges] + [(end, p.rest)] + [(end + PAUSE / 4 + t, v) for t, v in p.wave(p.message(r), r)]
        plan = [x for x in plan if x[0] < cut] + [(cut, tuple(r.getrandbits(1) for _ in range(3)))]
        b.play(plan)
        b.clock(int(PAUSE / CLOCK_NS) + r.randint(1, 5000))
        q = Protocol(f"{seed}/{i}", r.randrange(1000), EASY)
        wrong += visit(b, q, r, 1) != [None]
    return "devices", "right" if not wrong and not b.foul else "wrong"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("what", choices=["formats", "sloppy", "damaged", "hostile", "swapped"])
    a.add_argument("--seed", default="a")
    a.add_argument("--count", type=int, default=160)
    a.add_argument("--jobs", type=int, default=4)
    o = a.parse_args()
    n = range(o.count)
    jobs = {"formats": [(o.seed, i, SLOW) for i in n] + [("fast" + o.seed, i, FAST) for i in n],
            "sloppy": [(o.seed, i, off) for off in (-30, -20, -15, -10, -5, 0, 5, 10, 15, 20, 25, 30) for i in range(o.count // 8)],
            "damaged": [(o.seed, i, turned) for turned in (1, 2, 3, 8, 40) for i in range(o.count // 4)],
            "hostile": [(o.seed, i) for i in n] + [(o.seed, i, True) for i in range(o.count // 8)], "swapped": [(o.seed, i) for i in n]}[o.what]
    with multiprocessing.Pool(o.jobs) as pool:
        found = pool.map(globals()[o.what], jobs, chunksize=1)
    if o.what == "formats":
        for name, part in (("40 to 4000 ns", found[:o.count]), ("20 to 150 ns", found[o.count:])):
            print(f"shortest pulse {name}, {len(part)} protocols, three messages each: taught over the wire", sum(x[2] == "right" for x in part),
                  "right, loaded by the host", sum(x[3] == "right" for x in part), "right, not taught", sum(x[4] == "right" for x in part), "right")
            print("   taught right but loaded wrong", sum(x[2:4] == ("right", "wrong") for x in part), "and the other way round",
                  sum(x[2:4] == ("wrong", "right") for x in part), "| wrong when taught:", dict(Counter(x[:2] for x in part if x[2] == "wrong")))
        return
    for k in sorted({x[0] for x in found}, key=str):
        print(k, dict(Counter(x[1] for x in found if x[0] == k)))


if __name__ == "__main__":
    main()
