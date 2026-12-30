"""A device is pulled out in the middle of a message, or starts anew. Is it understood again when it comes back? And does the watcher for silence
(teach/silence.py) that sees to it do any harm to a device that nobody pulls out?

  python broken/broken.py cut shout|nfc|sing SEED 0 40 [before] [song 0.1]    one message is broken off anywhere, five whole ones follow
  python broken/broken.py whole shout|nfc|sing SEED 0 20 [hasty]   whole messages with pauses of any length between them

`before`: the program without the repair. `hasty`: asks first for silence and then for something unfinished; then the first bit of a new message, which
comes just in between, looks like the rest of an old one."""

import math
import os
import random
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("../shout", "../nfc", "../hear", "../sing")]

import nfctag  # noqa: E402
from party import ROUNDS, Sender, talker  # noqa: E402
from sing import Singer as Song  # noqa: E402
from lib.board import CLOCK_NS  # noqa: E402

BEFORE = dict(nfc=[("        beq  hush\n", "        beq  none\n")], shout=[("        beq  hush\n", "        beq  feed\n")],
              sing=[("        bne  heard\n        in   r1, BITS1 ", "        bne  heard\n        b    none ")])
QUIET = "        in   r1, LANES2                         ; and silence (teach/silence.py; asked second, or the first bit of a new one would be taken for old)\n"
SUNG = QUIET[8:].replace("                         ;", "                 ;")
HASTY = dict(nfc=[("hush:   in   r1, BITS1 ", "hush:   in   r1, LANES2\n        beq  none\n        in   r1, BITS1 "),
                  ("part:   " + QUIET[8:] + "        beq  none\n", "part:   nop\n")],
             shout=[("hush:   in   r1, BITS1 ", "hush:   in   r1, LANES2\n        beq  feed\n        in   r1, BITS1 "),
                    (QUIET + "        beq  feed\n", "")],
             sing=[("        bne  heard\n        in   r1, BITS1 ", "        bne  heard\n        in   r1, LANES2\n        beq  none\n        in   r1, BITS1 "),
                   ("part:   " + SUNG + "        beq  none\n", "part:\n")])


class Bench:
    def __init__(self, kind, seed, i, change=None, shortest=(40, 4000), chip=None):
        self.p, self.lesson, self.kind = *talker(seed, i, shortest), kind
        self.r = random.Random(f"broken/{seed}/{i}")
        k = dict(change=(change or {}).get(kind, ()), **(dict(chip=chip) if chip else {}))
        if kind == "sing":
            self.b = Song(self.lesson, "fastest", **k)
            return
        if kind == "shout":
            self.b = Sender(1, ROUNDS[0], self.lesson, **k)
            self.place = self.b.names["WAIT"]
        else:
            self.b = nfctag.Tag(self.lesson, **k)
            self.b.sim.uio_in |= 1 << nfctag.FIELD
            self.place = self.b.names["NEW"]

    def idle(self, clocks):
        """(Board.clock looks at everything after every clock and takes a hundred times as long)"""
        s, end = self.b.sim, self.b.n + clocks
        while self.b.n < end:
            self.b.n += s.quiet(end - self.b.n)

    def play(self, events, more=1500):
        begin = self.b.ns + 100 + self.r.uniform(0, CLOCK_NS)           # it knows nothing of our clock
        for t, v in events:                                             # (in this order, never sorted: an edge that shakes can overtake)
            self.idle(max(0, math.ceil((begin + max(0, t)) / CLOCK_NS) - self.b.n))
            self.b.wire(v)
        self.idle(int(3 * self.p.period / CLOCK_NS) + more)

    def message(self):
        """The device says something whole. Does the chip have it?"""
        m = self.p.message(self.r)
        self.play(self.p.wave(m, self.r))
        if self.kind == "sing":                                 # the last words in its ring; it fetches them late while it works out a text
            for _ in range(5):
                head, ring = self.b.read(self.b.names["HEAD"]), self.b.read(self.b.names["RING"], 16)
                if self.lesson.got([ring[head - self.p.count + k & 15] for k in range(self.p.count)]) == m:
                    return True
                self.idle(3000)
            return False
        ws = self.b.read(self.place, self.p.count)
        return self.lesson.got(ws if isinstance(ws, list) else [ws]) == m

    def cut(self):
        """It begins to say something, and is gone: the wires go to rest at that moment"""
        w = self.p.wave(self.p.message(self.r), self.r)
        k = self.r.randrange(1, len(w))
        self.play(w[:k] + [(w[k][0], self.p.rest)])


def cut(kind, seed, i, change=None, pause=3e-3, song=0, **k):
    """Which of the five messages after the accident are right? `song`: the singing chip has been at it for so many seconds"""
    t = Bench(kind, seed, i, change, **k)
    if song or kind != "sing":
        assert t.message(), "not even before"
    t.idle(int(song * 60e6))
    t.cut()
    t.idle(int(pause * 60e6))
    return t.p, [t.message() for _ in range(5)]


def whole(kind, seed, i, change=None, messages=60, shortest=(40, 400), **k):
    """How many of so many are wrong?"""
    t, wrong = Bench(kind, seed, i, change, shortest, **k), 0
    for _ in range(messages):
        t.idle(int(t.r.choice((t.r.uniform(0, 8000), t.r.uniform(8000, 9500), t.r.uniform(9500, 30000)))))
        wrong += not t.message()
    return wrong


if __name__ == "__main__":
    what, kind, seed, a, b = *sys.argv[1:4], int(sys.argv[4]), int(sys.argv[5])
    song = float(sys.argv[sys.argv.index("song") + 1]) if "song" in sys.argv else 0
    change = BEFORE if "before" in sys.argv else HASTY if "hasty" in sys.argv else None
    if what == "cut":
        out = Counter()
        for i in range(a, b):
            p, right = cut(kind, seed, i, change, song=song)
            out[p.family, "".join("x."[x] for x in right)] += 1
        good = sum(n for (_, x), n in out.items() if x == ".....")
        print(kind, f"understood from the first message on: {good} of {b - a}, never again: {sum(n for (_, x), n in out.items() if x == 'xxxxx')}",
              dict(sum((Counter({f: n}) for (f, x), n in out.items() if x != "....."), Counter())))
    else:
        wrong = [whole(kind, seed, i, change) for i in range(a, b)]
        print(kind, f"{sum(wrong)} of {60 * (b - a)} whole messages wrong, {sum(map(bool, wrong))} of {b - a} devices")
