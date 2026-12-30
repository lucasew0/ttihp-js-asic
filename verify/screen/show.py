"""Made-up devices talk, the chip draws, a strict monitor watches every picture.

  python screen/show.py calm SEED 0 4       pauses of 0.1 to 30 ms: every picture shows the last seven messages, the newest one at most a picture late
  python screen/show.py torrent SEED 0 4    the device never stops: whatever is shown was said, whole, and in this order
  python screen/show.py pulled SEED 0 4     now and then a message is broken off and the device is back after 3 ms
  python screen/show.py rubbish SEED 0 4    noise on the device's wires: the picture stays in step, only whole figures
  python screen/show.py photo SEED 0 1 FILE.png"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../shout")]

import monitor  # noqa: E402
from monitor import CLOCK, Complaint, need  # noqa: E402
from screen import FIGURES, Screen, wide  # noqa: E402
from party import talker  # noqa: E402

DRAWN = (35 + 480 - 126 + 6) * 31779                           # ns after a picture's beginning by which the chip has asked for the next one's news


def said(lesson, text):
    ws = [int(text[k:k + 4], 16) for k in range(0, len(text), 4)]
    return lesson.got(ws)


def play(kind, seed, i, pictures=7, change=(), **k):
    """-> (protocol, lesson, [picture], [its beginning, ns], [(end of a message, its bits, was it whole?)])"""
    p, lesson = talker(seed, i)
    r, s = random.Random(f"screen/{seed}/{i}"), Screen(lesson, change=change, **k)
    long, t, plan, talk = (pictures + 2.2) * 16.69e6, 2000 + r.random() * CLOCK, [], []
    while t < long:
        if kind == "rubbish":
            t += r.choice((r.uniform(20, 200), r.uniform(100, 5000), r.uniform(1e3, 1e6)))
            plan.append((t, tuple(r.getrandbits(1) for _ in range(3))))
            continue
        m = p.message(r)
        w = [(t + max(0, x), v) for x, v in p.wave(m, r)]
        if kind == "pulled" and r.random() < 0.3:
            w = w[:r.randrange(1, len(w))]
            plan += w + [(w[-1][0], p.rest)]
            talk.append((w[-1][0], m, False))                   # (if only its end is missing it may have been understood)
            t = w[-1][0] + 3e6
            continue
        plan += w
        talk.append((w[-1][0], m, True))
        t = w[-1][0] + 3 * p.period + (r.uniform(20e3, 60e3) if kind == "torrent" else r.choice((r.uniform(1e5, 1e6), r.uniform(1e6, 3e7))))
    zero = s.ns
    changes = [(a - zero / CLOCK, v) for a, v in s.run(int(long / CLOCK), plan)]
    at = [a * CLOCK for (_, u), (a, v) in zip(changes, changes[1:]) if u & monitor.VS and not v & monitor.VS]
    return p, lesson, monitor.pictures(changes), at[1:], talk


def judge(kind, lesson, pictures, at, talk):
    """Complaint, or how many different messages were seen"""
    before, seen = [], set()
    for picture, t, t0 in zip(pictures, at, [at[0] - 16.69e6, *at]):
        rows = monitor.read(picture, FIGURES, lesson.p.count, wide(lesson.p.count))
        need(all(inv == (k == len(rows) - 1) for k, (inv, _) in enumerate(rows)), "not only the newest line is inverted")
        rows = [said(lesson, x) for _, x in rows]
        if kind == "rubbish":
            continue
        last = [n for n, (_, m, _) in enumerate(talk) if rows and m == rows[-1]]
        new = [n for n, (end, _, _) in enumerate(talk) if end < t]
        old = [n for n, (end, _, sure) in enumerate(talk) if sure and end < t0 + DRAWN - 1e6]
        need(rows or not old, "nothing shown")
        if not rows:
            continue
        fine = last and any((old or [0])[-1] <= n <= (new or [-1])[-1] for n in last)
        # (a listener that counts time takes the rest after an accident for bits, and no one can know better: such a message may be shown until the next)
        broken = [n for n in new if not talk[n][2] and n >= (old or [0])[-1]]
        need(fine or broken, "the newest line is not the last message")
        need(rows == before or rows[:-1] == before or rows[:-1] == before[1:], "the older lines are not those of the picture before")
        before = rows
        seen.add(tuple(rows[-1]))
    return len(seen)


def trial(kind, seed, i, **k):
    """(protocol, None or what the monitor or the reader complains about, different messages seen)"""
    p, lesson = talker(seed, i)
    try:
        p, lesson, pictures, at, talk = play(kind, seed, i, **k)
        return p, None, judge(kind, lesson, pictures, at, talk)
    except Complaint as e:
        return p, str(e), 0


if __name__ == "__main__":
    kind, seed, a, b = *sys.argv[1:3], int(sys.argv[3]), int(sys.argv[4])
    if kind == "photo":
        p, lesson, pictures, *_ = play("calm", seed, a, 11)
        monitor.png(pictures[-1], sys.argv[5])
        print(p.name, p.family, monitor.read(pictures[-1], FIGURES, p.count, wide(p.count)))
        raise SystemExit
    good = 0
    for i in range(a, b):
        p, wrong, seen = trial(kind, seed, i)
        good += not wrong
        print(kind, p.name, p.family, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", wrong or f"right, {seen} messages seen", flush=True)
    print(kind, good, "right of", b - a)
