"""The delay that lies in the chip, outside of a simulator that only knows clocks: 63 cells in six parts, each cell a little different, a pin that is never
sampled at quite the same moment, and a flip-flop that may say anything if the pin changes just then. Times in ns."""

import bisect
import random

# (rising, falling) edge through one delay cell, and through a multiplexer: the cells' library at the three corners, with the loads of our rough layout
CELL = {"fast": (0.249, 0.255), "typical": (0.364, 0.379), "slow": (0.577, 0.608)}
GATE = {"fast": (0.085, 0.086), "typical": (0.137, 0.131), "slow": (0.218, 0.210)}


def corner(k):
    """-1 fast (-40 degrees, 1.32 V), 0 typical, 1 slow (125 degrees, 1.08 V), or anything between: cell and multiplexer"""
    def between(table):
        end = table["slow" if k > 0 else "fast"]
        return [m + abs(k) * (e - m) for m, e in zip(table["typical"], end)]
    return between(CELL), between(GATE)


CLOCK = 1e3 / 60


class Line:
    def __init__(self, k=0.0, seed=0, spread=0.03, shake=0.05, window=0.03):
        """`k`: the corner. `spread`: of one cell, one sigma. `shake`: of the moment of sampling. `window`: of the flip-flop, +-"""
        r = self.r = random.Random(f"{seed}/line")
        cell, gate = corner(k)
        uneven = [[r.gauss(1, spread) for _ in range(1 << i)] for i in range(6)]
        self.parts = [[c * sum(u) for u in uneven] for c in cell]                       # of a rising edge, of a falling one
        self.gates, self.shake, self.window = [7.5 * g for g in gate], shake, window
        self.since, self.was = 0.0, 0

    def late(self, steps):
        """How much later a rising edge comes out, and a falling one"""
        return [g + sum(p for i, p in enumerate(parts) if steps >> i & 1) for g, parts in zip(self.gates, self.parts)]

    def see(self, late_set, now, level):
        """What the first flip-flop takes in. `level`(pin, t): the pin at any moment"""
        if late_set != self.was:
            self.was, self.since = late_set, now
        on, ring, pin, steps = late_set >> 10, late_set >> 9 & 1, late_set >> 6 & 7, late_set & 63
        if not on:
            return 0
        (up, down), t = self.late(steps), now + self.r.gauss(0, self.shake)
        if ring:
            return int((t - self.since) % (up + down) > up)
        a, b = (level(pin, t - up + x) | level(pin, t - down + x) for x in (-self.window, self.window))
        return a if a == b else self.r.getrandbits(1)


class Level:
    """A digital wire that remembers its past"""

    def __init__(self, level=0):
        self.t, self.v = [-1e9], [level]

    def put(self, t, v):
        if v != self.v[-1]:
            assert t >= self.t[-1]
            self.t.append(t)
            self.v.append(v)
            if len(self.t) > 4000:
                del self.t[:2000], self.v[:2000]

    def at(self, t):
        return self.v[bisect.bisect_right(self.t, t) - 1]
