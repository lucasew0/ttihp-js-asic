"""The computer beside the chip writes everything again that never changes, over and over, while the chip works. After each round it may ask the
chip a question or two (`look`). What it can't reach has to find its way back by itself."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../cable")]

import flip  # noqa: E402,F401  (first: it sets the paths)
from lib.board import R  # noqa: E402

SETTINGS = [R.E_WRAP, R.E_DIV_FRAC, R.E_SHIFT, R.E_CODE, R.E_LANEIN0, R.E_LANEIN1, R.E_SSCFG] + [R.E_REFLEX + i for i in range(8)]


def rounds(fixed, burst=32):
    """`fixed`: address -> word. As few writes as possible, none longer than `burst` words"""
    out = []
    for a in sorted(fixed):
        if out and out[-1][0] + len(out[-1][1]) == a and len(out[-1][1]) < burst:
            out[-1][1].append(fixed[a])
        else:
            out.append((a, [fixed[a]]))
    return out


class Nurse:
    def __init__(self, fixed, burst=64, look=None):
        self.todo, self.at, self.done, self.look = rounds(fixed, burst), 0, 0, look

    def __call__(self, end):
        end.write(*self.todo[self.at])
        self.at += 1
        if self.at == len(self.todo):
            self.at, self.done = 0, self.done + 1
            if self.look:
                self.look(end)
