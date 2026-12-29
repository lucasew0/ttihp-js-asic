"""Made-up devices at the end of a cable. The chip speaks to them, and has to know the length of the cable, and where it is cut while it speaks.

  python3 cut.py SEED 0 40            protocols 0 to 39 (pulses of 100 to 4,000 ns), a cable of 2 to 100 m each; then somebody cuts it"""

import random
import sys
from collections import Counter

from span import CLOCK_METRES, NONE, Cable, Speaker  # isort: skip  (first: it sets the paths)
from lesson import Lesson
from made_up import Protocol
from plug import Socket


def far(cable, before, wave):
    """The same edges as the other end sees them"""
    c = Cable(cable.metres, cable.source, cable.end, cable.loss, limits=cable.limits)
    for t, v in wave:
        c.edge(t, v)
    out, level, seen = [], before, before
    for t, a in sorted(c.far):
        level += a
        now = 1 if level > c.limits[1] else 0 if level < c.limits[0] else seen
        if now != seen:
            out.append((t, now))
            seen = now
    return out


def say(b, r):
    """One message. Whether the device at the other end got it, and what the chip then says about the cable: words for the host"""
    p, lesson = b.lesson.p, b.lesson
    bits = p.message(r)
    b.fresh()
    b.clock(200)                                        # quiet
    since = b.ns
    b.say(lesson.send(bits))
    wave = p.wave(bits, r)
    b.clock(int((1.6 * wave[-1][0] + 12 * p.period + 2500) / 16.667) + 600)
    before, waves = b.sent(since)
    waves = [far(b.cable, before[i], w) if before[i] is not None else w for i, w in enumerate(waves)]
    if p.lanes > 1:
        waves[0].insert(0, (0.0, before[0]))
        waves[2].insert(0, (0.0, before[2]))
    return p.judge(bits, *waves) if before[int(p.lanes > 1)] == p.rest[int(p.lanes > 1)] else f"at rest {before}", Socket.heard(b)


def one(seed, i, shortest=(100, 4000)):
    """A cable of 2 to 100 m, four messages, somebody cuts it, four more. How it went, and what the chip said"""
    k = 16 * (i // 7) + 8 + i % 7
    p, r = Protocol(seed, k, shortest), random.Random(f"{seed}/{k}/cut")
    lesson, metres = Lesson(p), r.uniform(2, 100)
    b = Speaker(lesson, Cable(metres))
    b.allowed = 0xE
    b.teach(lesson.words, p.rest)
    got = [say(b, r) for _ in range(4)]
    b.cable.metres = cut = r.uniform(1, metres)
    after = [say(b, r)[1] for _ in range(4)]
    said, then = [w for _, ws in got for w in ws], [w for ws in after for w in ws]
    best = p.pulse * 0.95 > 2 * metres * b.cable.ns + 20                # does the shortest pulse last until its echo is back?
    last = then or said
    how = dict(message=not any(bad for bad, _ in got), length=bool(said) and near(said[-1], metres), early=any(w < clocks(m) - 1.5 for m, ws in ((metres, said), (cut, then)) for w in ws),
               cut=bool(last) and (near(last[-1], cut) or not then and metres - cut < 2 * CLOCK_METRES + 0.5))
    return p, best, metres, cut, said, then, how


def clocks(metres):
    """What the chip should say, not rounded"""
    return metres / CLOCK_METRES - 0.5


def near(word, metres):
    """To one and a half clocks, 2.5 m"""
    return word != NONE and abs(word - clocks(metres)) <= 1.5


if __name__ == "__main__":
    seed, a, z = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    count = Counter()
    for i in range(a, z):
        p, best, m, c, said, then, how = one(seed, i)
        count.update(["protocols"] + [("long pulses, " if best else "short pulses, ") + k for k, v in how.items() if v] + ["long pulses"] * best)
        if best and not all(v != (k == "early") for k, v in how.items()):
            print(i, p.family, round(p.pulse), "ns", f"{m:.1f} m = {clocks(m):.1f}", said, f"cut at {c:.1f} m = {clocks(c):.1f}", then, how, flush=True)
    print(dict(sorted(count.items())))
