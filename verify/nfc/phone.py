"""Made-up devices speak, a phone is held to the chip, and what the phone's page is told is compared with what the device said.

  python3 phone.py SEED 0 40          the device speaks, then the phone comes
  python3 phone.py SEED 0 40 busy     the device goes on speaking all the time while the phone reads again and again

Before that the listener is asked for its proof (hear/hear.py). A device that it can't promise to hear is refused, not played."""

import os
import random
import sys

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../hear"))
from nfctag import FIELD, LOAD, Tag  # isort: skip  (first: it sets the paths)
from hear import check
from lesson import Lesson
from lib.board import CLOCK_NS
from made_up import Protocol
from reader import Reader, Wrong, url


def talker(seed, i, shortest=(40, 4000)):
    """The i-th made-up protocol in which the device talks (the families in turn), its lesson and a source of chance"""
    k = 16 * (i // 7) + i % 7
    p = Protocol(seed, k, shortest)
    return p, Lesson(p), random.Random(f"{seed}/{k}/talk")


def sure(seed, i):
    """Does the proof promise that the chip hears this device? (None: too many situations to finish)"""
    word = check(*talker(seed, i)[:2], limit=10).word
    return None if word == "unknown" else word == "proved"


class Table:
    """The chip, a device and a phone"""

    def __init__(self, seed, i, change=(), **k):
        self.p, self.lesson, self.rnd = talker(seed, i)
        self.tag = Tag(self.lesson, change=change)
        self.phone = Reader(self.tag, FIELD, LOAD, seed=f"{seed}/{i}", **k)
        self.phone.every, self.plan = self.every, []

    def every(self, _):
        while self.plan and self.plan[0][0] <= self.tag.ns:
            self.tag.wire(self.plan.pop(0)[1])

    def say(self, n, start=None):
        """The device says n messages -> them, and how many us it takes. It knows nothing of our clock, so it begins anywhere between two ticks"""
        ms = [self.p.message(self.rnd) for _ in range(n)]
        plan, end = self.tag.device(ms, self.rnd)
        begin = (start or self.tag.ns) + self.rnd.uniform(0, CLOCK_NS)
        self.plan += [(t + begin, v) for t, v in plan]
        return ms, end / 1000

    def shown(self):
        """What the phone's page gets: the bits of the message"""
        text = url(self.phone.message()).split("#")[1]
        return self.lesson.got([int(text[k:k + 4], 16) for k in range(0, len(text), 4)])


def quiet(seed, i, **k):
    t = Table(seed, i, **k)
    said, us = t.say(t.rnd.randint(1, 3))
    t.phone.rest(us + 11000)
    t.phone.find()
    return t, t.shown() == said[-1], 1


def busy(seed, i, change=()):
    """The device goes on speaking, about once a millisecond. Whatever the phone sees must be one of the messages, whole, and never older than the
    one before. -> (table, right, how many different messages the phone has seen)"""
    t = Table(seed, i, change)
    said = []
    while not t.plan or t.plan[-1][0] < t.tag.ns + 150e6:
        ms, _ = t.say(1, start=t.plan[-1][0] + t.rnd.uniform(5e4, 2e6) if t.plan else None)
        said += ms
    t.phone.rest(15000)
    last, news = -1, 0
    for _ in range(4):
        t.phone.find()
        for _ in range(2):
            now = t.shown()
            at = [k for k in range(max(last, 0), len(said)) if said[k] == now]
            if not at:
                return t, False, news
            news += at[0] > last
            last = at[0]
        t.phone.halt()
        t.phone.off.append((t.tag.ns, t.tag.ns + 3e6))          # the field goes, and comes back
        t.phone.rest(t.rnd.uniform(8000, 18000))
    return t, True, news


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    good, refused, err, waits, news = 0, [], [], [], 0
    for i in range(a, b):
        if sure(seed, i) is False:
            refused.append(f"{talker(seed, i)[0].family} {talker(seed, i)[0].pulse:.0f} ns")
            continue
        try:
            t, ok, n = (busy if "busy" in sys.argv else quiet)(seed, i)
        except Wrong as e:
            ok, t, n = f"WRONG {e}", None, 0
        good += ok is True
        news += n
        if ok is not True:
            print(i, ok, flush=True)
        if t:
            err += t.phone.err
            waits += t.phone.waits
    print(f"{good} of {b - a - len(refused)}, refused {len(refused)} {refused}; answers begin {min(err):.0f} to {max(err):.0f} ns after their moment, {min(waits)} to {max(waits)} bit times after the question; {news} messages")
