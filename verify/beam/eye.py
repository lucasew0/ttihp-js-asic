"""Somebody who sees nothing but the monitor: which points are lit, what voltages that means, and what is wrong with the wire.

It knows the manual: 48 rows of 64 points, dashed lines at 0 V and at the supply, thin inside of areas in which the wire is sometimes, short strokes at the bottom
for the length of the picture. A row may change from its old points to its new ones while the beam is in it, once."""

import math

import numpy as np

from monitor import Complaint, need

ROWS, POINTS, HIGH, WIDE = 48, 64, 9, 22 / 60e6 * 25.175e6      # HIGH, WIDE: of one point, in lines and points of the monitor
DASH = np.array([i % 8 < 4 for i in range(POINTS)])
ROW = 3 / 208 * (68 + 33) / (68 + 33 + 3.3) * 68 / 33          # of the supply: 0.1 V at 3.3 V
LOOK_NS = [1e3 / 60 * n for n in (1, 3, 15, 60)]


def points(picture):
    """480 x 640 -> (48 x 64 array, rows that changed under the beam)"""
    need(set(np.unique(picture)) <= {0, 0x77}, "a colour that nobody asked for")
    on = picture > 0
    ys, xs = np.nonzero(on)
    need(len(ys), "a dark screen")
    top = (480 - ROWS * HIGH) // 2
    why = None
    for shift in (0, -0.5, 0.5, -1, 1, -1.5, 1.5, -2, 2):
        left = (640 - POINTS * WIDE) / 2 + shift
        a = np.round(left + np.arange(POINTS) * WIDE).astype(int)
        middle = np.round(left + (np.arange(POINTS) + 0.5) * WIDE).astype(int)
        lines = on[top:top + ROWS * HIGH, :][:, middle]
        again = np.zeros_like(on)
        for c, (x0, x1) in enumerate(zip(a, [*a[1:], round(left + POINTS * WIDE)])):
            again[top:top + ROWS * HIGH, x0:x1] = lines[:, c:c + 1]
        wrong = (again != on)
        # (an edge may be one point of the monitor to the left or right of where it was expected)
        near = np.zeros(640, bool)
        for x in [*a, round(left + POINTS * WIDE)]:
            near[max(0, x - 1):x + 1] = True
        if not wrong[:, ~near].any():
            break
        why = why or "points that are not in the grid"
    else:
        raise Complaint(why)
    out, torn = np.zeros((ROWS, POINTS), bool), 0
    for r in range(ROWS):
        part = lines[r * HIGH:(r + 1) * HIGH]
        changes = [k for k in range(1, HIGH) if (part[k] != part[k - 1]).any()]
        # (the four words of a row are put in place one after the other: they may come in two lines that follow each other)
        need(not changes or changes[-1] - changes[0] <= 1, f"row {r} changes in lines {changes}")
        torn += bool(changes)
        out[r] = part[-1]
    return out, torn


class Seen:
    """What the screen says. high, low: arrays over the 64 moments, in parts of the supply; base: 0 to 3"""

    def __init__(self, picture):
        p, self.torn = points(picture)
        strokes = p[-1]
        self.base = int(np.diff(strokes.astype(int), prepend=0).clip(0).sum()) - 1
        need(0 <= self.base <= 3, "no time base")
        rows = [r for r in range(ROWS - 1) if (p[r] | ~DASH).all()]
        # the pair whose distance is that of 0 V and the supply (a wire that is always at one voltage is a line too, but not a dashed one)
        pairs = [(b - a, a, b) for a in rows for b in rows if 28 <= b - a <= 38]
        need(pairs, "no dashed lines")
        self.lines = min(pairs, key=lambda x: (p[x[1]].all() + p[x[2]].all(), abs(x[0] - 33), x))[1:]
        a, b = self.lines
        p = p[:-1].copy()
        for r in (a, b):                                        # what of the line belongs to the curve? What goes on beside, above or below it
            if p[r].all():
                continue
            real = p[r] & ~DASH
            for c in np.nonzero(DASH)[0]:
                sides = [real[x] for x in (c // 8 * 8 - 1, c // 8 * 8 + 4) if 0 <= x < POINTS]
                p[r, c] = all(sides) or (p[r - 1, c] if r == b else p[r + 1, c]) and any(sides)
        self.p = p
        # the pin changes a little higher on the way up than on the way down. So the manual says: count the top of the curve down from the upper line and
        # its bottom up from the lower one, 0.1 V for each row
        top = [next((r for r in range(ROWS - 1) if p[r, c]), None) for c in range(POINTS)]
        bottom = [next((r for r in range(ROWS - 1)[::-1] if p[r, c]), None) for c in range(POINTS)]
        self.empty = sum(t is None for t in top)
        self.high = np.array([math.nan if t is None else 1 - (t - a) * ROW for t in top])
        self.low = np.array([math.nan if t is None else (b - t) * ROW for t in bottom])
        self.tick = LOOK_NS[self.base]


def verdict(wide, near, pulse):
    """`wide`: a picture with some pulses on it, for the levels; `near`: one with little more than the shortest pulse, for its edge.
    -> dict(word, high, low, tau in ns)"""
    high, low = np.nanquantile(wide.high, 0.9), np.nanquantile(wide.low, 0.1)
    out = dict(high=high, low=low, tau=None)
    if high - low < 0.2:
        return out | dict(word="flat")
    if high > 0.7:                                              # from half way up, where the picture begins, until it is nearly there. (Lower than that it
                                                                # has hardly anything to rise: a sound device of 2.2 V was called slow once)
        there = next((c for c in range(POINTS) if near.high[c] >= high - 0.06), POINTS)
        out["tau"] = there * near.tick / math.log((high - 0.5) / 0.06)
        if 2.3 * out["tau"] > 0.6 * pulse:
            return out | dict(word="rises too slowly")
    return out | dict(word="low too high" if low > 0.2 else "high too low" if high < 0.8 else "fine")
