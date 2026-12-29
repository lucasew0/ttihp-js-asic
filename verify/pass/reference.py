"""The waveform a teacher must put out, worked out in Python, and the proof that it is exactly idea 58's lesson.

A lesson is words of 16 bits. On the wire each bit is a cell of 3 units: high for 1 unit then low (a 0), or high for 2 units then low (a 1); a mark is
high for 4 units; see teach/lesson.py `pulses`. In cells of one unit that is: a 0 is [high, low, low], a 1 is [high, high, low], the mark is four highs.
So the teacher emits, in one-unit cells: six lows, four highs (the mark), two lows, then for every bit `high`, the bit, `low`, then lows to the end.

This is what the chip's emitter builds cell by cell (see pass.py); here it is in Python, to compare with `pulses`."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "teach"), os.path.join(HERE, "..")]

from teach import UNIT  # noqa: E402  (first: it sets the paths)
from lesson import pulses  # noqa: E402
from lib.board import CLOCK_NS as CLOCK  # noqa: E402


def cells(words, tail=30):
    """The lesson as one-unit cells, 1 high and 0 low"""
    out = [0] * 6 + [1] * 4 + [0] * 2
    for w in words:
        for i in range(15, -1, -1):
            out += [1, w >> i & 1, 0]
    return out + [0] * tail


def wave_of(cells):
    """Those cells as [(ns, level)], the same shape `pulses` returns"""
    out, last = [(0.0, 0)], 0
    for i, v in enumerate(cells):
        if v != last:
            out.append((i * UNIT * CLOCK, v))
            last = v
    return out


def same_as_pulses(words):
    mine = wave_of(cells(words))
    theirs, _ = pulses(words)
    return [(round(t), v) for t, v in mine] == [(round(t), v) for t, v in theirs]


if __name__ == "__main__":
    import random
    r = random.Random(1)
    for n in (1, 2, 17, 33):
        words = [r.getrandbits(16) for _ in range(n)]
        print(n, "words:", "same as idea 58" if same_as_pulses(words) else "DIFFERENT")
