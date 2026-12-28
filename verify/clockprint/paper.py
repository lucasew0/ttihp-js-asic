"""The same firmware on paper: from the clocks in which the edges arrive to the same sums and alarms, a few hundred times
faster than the simulated chip. test_clockprint.py holds the two against each other."""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import canbus as B  # noqa: E402
import voices as V  # noqa: E402


class PaperBus(B.Bus):
    def __init__(self, rng, limit=V.LIMIT, fine=V.FINE, learn=V.LEARN, long=V.LONG, **kw):
        super().__init__(rng, files=None, **kw)
        self.limit, self.fine, self.learn, self.long = limit, fine, learn, long
        self.table, self.alarms, self.falls, self.sums = {}, [], [], []

    def to(self, t, level):
        if not level:
            self.falls.append(math.ceil(t / self.tick))

    def send(self, frame, *a, **kw):
        self.falls = []
        super().send(frame, *a, **kw)
        kind = int("".join(map(str, frame.wire()[:16])), 2)
        e = [t for t in self.falls[1:] if t - self.falls[0] >= round(15.5 * V.BIT)][:-1]
        s = self.table.setdefault(kind, dict(bits=0, sum=V.MIDDLE, voice=0, count=0, last=0, long=0, n=0, before=0))
        n, r = divmod(sum(e[-1 - k] - e[k] for k in range(min(4, len(e) // 2))) + 60, V.BIT)
        s["bits"] += n
        s["sum"] += r - 60
        if s["bits"] >= V.WINDOW:
            self.judge(kind, s)
            s["bits"], s["sum"] = 0, V.MIDDLE

    def judge(self, kind, s):
        x = s["last"] = s["sum"]
        self.sums.append((kind, x))
        if not s["count"]:
            s["voice"] = x << 3
        else:
            d = x - (s["voice"] >> 3)
            if s["count"] >= self.learn and abs(d) >= self.limit:
                s["long"] = s["n"] = 0
                return self.alarm(kind, x)
            s["voice"] += d
        s["count"] = min(255, s["count"] + 1)
        if s["count"] >= self.learn:
            s["long"], s["n"] = s["long"] + x & 0xFFFF, s["n"] + 1
            if s["n"] == self.long:
                total, s["long"], s["n"] = s["long"], 0, 0
                d = (total - s["before"] + 0x8000 & 0xFFFF) - 0x8000
                if s["before"] and abs(d) >= self.fine:
                    s["last"] = total // self.long
                    return self.alarm(kind, s["last"])
                s["before"] = total

    def alarm(self, kind, x):
        near = [(abs((s["voice"] >> 3) - x), i, k) for i, (k, s) in enumerate(self.table.items()) if k != kind]
        far, _, who = min(near or [(0x7FFF, 0, 0)])
        self.alarms.append((kind, x - V.MIDDLE, who, far))
