"""From a made-up device to the phone, everything on the Verilog.

  python3 device.py whole SEED 0 4    protocols 0 to 3: the device talks, the chip sings, ggwave reads (about a minute each)
  python3 device.py normal SEED 0 4   the same at ggwave's slowest speed, the best one
  python3 device.py during SEED 0 4   the device goes on talking while the chip sings
  python3 device.py text SEED 0 40    only until the chip begins to sing: is the text with its redundancy right? (a second each)"""

import random
import sys

from sing import WORDS, Singer, ecc, edges, levels, redundancy, tones  # isort: skip  (first: it sets the paths)
from ears import microphone, phone, speaker
from lesson import Lesson
from made_up import Protocol

HEX = set(b"0123456789ABCDEF")


def talker(seed, i, shortest=(40, 4000)):
    """The i-th made-up protocol in which the device talks (the families in turn), its lesson and a source of chance"""
    k = 16 * (i // 7) + i % 7
    p = Protocol(seed, k, shortest)
    return p, Lesson(p), random.Random(f"{seed}/{k}/talk")


def meaning(lesson, text, n):
    """The bits of n messages from the text on the phone"""
    if set(text) - HEX or len(text) % (4 * n):
        return None
    ws = [int(text[k:k + 4], 16) for k in range(0, len(text), 4)]
    m = len(ws) // n
    return [lesson.got(ws[k * m:k * m + m]) for k in range(n)]


def some(p, r):
    return [p.message(r) for _ in range(r.randint(1, max(1, min(3, WORDS // p.count))))]


def length(size, speed="fastest"):
    """Clocks of a song of so many bytes"""
    return sum(n for _, n in tones(bytes(size), speed)) * 1280000


def whole(seed, i, speed="fastest"):
    p, lesson, r = talker(seed, i)
    s, ms = Singer(lesson, speed), some(p, r)
    plan, t = s.device(ms, r)
    s.run(t + length(4 * p.count * len(ms), speed) + 1500000, plan)
    got = phone(speaker(microphone(s.sound, s.n)))
    right = len(got) == 1 and meaning(lesson, got[0], len(ms)) == ms
    return p, right, f"{len(ms)} x {p.count} x {p.width} bits, {got}, {same(s, got, speed)}"


def same(s, got, speed):
    """Does the pin do what `levels` says, clock by clock? (the end's tones may come 40 us late, once: the byte-engine has 16 to work out)"""
    if len(got) != 1:
        return "not compared"
    want, late, d = edges(levels(got[0], speed)), 0, None
    for a, b in zip(s.sound, want):
        if d is not None and a - b != d:
            late += 1
            if not 0 < a - b - d < 2400:
                return "another sound"
        d = a - b
    return "as calculated" if len(want) == len(s.sound) and late < 2 else "another sound"


def during(seed, i):
    p, lesson, r = talker(seed, i)
    s, first = Singer(lesson, "fastest"), [p.message(r)]
    plan, t = s.device(first, r)
    s.run(t + 100000, plan)
    more = [p.message(r) for _ in range(min(4, WORDS // p.count))]
    plan, t = s.device(more, r, pause=150e-6)
    s.run(t, plan)
    s.run(length(4 * p.count) + length(4 * p.count * len(more)) - t + 2000000)
    got = phone(speaker(microphone(s.sound, s.n)))
    right = len(got) == 2 and meaning(lesson, got[0], 1) == first and meaning(lesson, got[1], len(more)) == more
    return p, right, f"1 and {len(more)} x {p.count} x {p.width} bits, {got}"


def normal(seed, i):
    return whole(seed, i, "normal")


def text(seed, i, change=()):
    p, lesson, r = talker(seed, i)
    s, ms = Singer(lesson, change=change), some(p, r)
    plan, t = s.device(ms, r)
    s.run(t + 500000, plan)
    m = s.read(s.names["MSG"], 50)
    data, right = bytes(x & 255 for x in m[3:3 + min(m[0], 32)]), False
    if m[0] == 4 * p.count * len(ms):
        right = meaning(lesson, data, len(ms)) == ms and m[1:3] == redundancy(m[:1], 2) and m[3 + m[0]:3 + m[0] + ecc(m[0])] == redundancy(data, ecc(m[0]))
    return p, right, f"{len(ms)} x {p.count} x {p.width} bits, {data}"


if __name__ == "__main__":
    what, seed, a, b = sys.argv[1:]
    good = 0
    for i in range(int(a), int(b)):
        p, right, what_else = globals()[what](seed, i)
        good += right
        if what != "text" or not right:
            print(p.name, p.family, f"{p.pulse:.0f} ns", "right" if right else "WRONG", what_else, sep=", ", flush=True)
    print(good, "right of", int(b) - int(a))
