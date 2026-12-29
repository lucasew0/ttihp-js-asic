"""One stored bit of one chip turns over: does the ring get well again?

    python kin/heal.py SEED FROM TO [ring|alone|trust]

ring: three chips. alone: one chip that nobody looks after, for comparison. trust: a ring whose chips hand on their words without a look at the sums"""

import random
import struct
import sys

from row import Row, flip, pair

PAUSE = 80000                           # clocks between two messages: a chip needs about twice as long for a round


class Patient:
    def __init__(self, seed, i, how="ring"):
        self.how, self.count = how, 1 if how == "alone" else 3
        r = random.Random(f"heal {seed} {i}")
        for n in range(20):
            self.b = b = Row(self.count, pair(f"heal {seed}", 1000 * i + n), needle=0 if how == "alone" else 1, trust=how == "trust")
            b.load()
            b.clock(200000 * self.count)
            b.sim.closed = int(self.count > 1)
            for _ in range(3):
                b.clock(2 * PAUSE)
            if not any(any(b.talk(range(self.count), r).values()) for _ in range(12)):
                break                   # (some pairs are at the limit of the strict judge even without us)
        raw = struct.pack(f"<{len(b.code)}H", *b.code)
        s, self.at = bytes(b.sim.snapshot()), []
        while (p := s.find(raw, self.at[-1] + 1 if self.at else 0)) >= 0:
            self.at.append(p)
        assert len(self.at) == self.count, "all chips have the same words"
        self.raw, self.begin, self.n = raw, b.sim.snapshot(), b.n

    def wounds(self):
        """In how many chips the words that never change have changed"""
        s = bytes(self.b.sim.snapshot())
        return sum(s[p:p + len(self.raw)] != self.raw for p in self.at)

    def trial(self, spot, bit, late, r, most=14):
        """(what became of it, wrong answers, messages until all was well)"""
        b = self.b
        b.sim.restore(self.begin)
        b.n = self.n
        b.clock(late)
        flip.prick(b.sim, spot, bit, b.clock)
        wrong, last = 0, 0
        for k in range(1, most + 1):
            bad = sum(v is not None for v in b.talk(range(self.count), r).values())
            hurt = self.wounds()
            wrong += bad
            if bad or hurt:
                last = k
            elif k - last == 3:
                return "right" if not last else "healed", wrong, last
            b.clock(PAUSE + r.randrange(PAUSE))
        return "never", wrong, last


def draw(r):
    """A stored bit, each as likely as any other"""
    x = r.randrange(sum(n for _, n in flip.SPOTS))
    for name, n in flip.SPOTS:
        if x < n:
            return name, x
        x -= n


if __name__ == "__main__":
    seed, a, z, how = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), (sys.argv[4:] or ["ring"])[0]
    p = Patient(seed, a, how)
    for i in range(a, z):
        r = random.Random(f"flip {seed} {i}")
        spot, bit = draw(r)
        print(i, how, *p.trial(spot, bit, r.randrange(150000), r), spot, bit, flush=True)
