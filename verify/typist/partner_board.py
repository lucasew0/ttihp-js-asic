"""The bench of lib/board.py, but the clock runs on by itself until something changes: a millisecond of silence costs nothing."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../cores")]

import test_cores as cores  # noqa: E402
from lib.board import CLOCK_NS, Board  # noqa: E402


class Bench(Board):
    def __init__(self, half=5):
        self.plan, self.at, self.device, self.look = [], 0, 0, None
        super().__init__(cores.CHIP, cores.TOP, half=half, uio_in=0xFF, ena=1)

    def clock(self, n=1):
        """`plan`: [(ns, levels of ui[4:2])] of the unknown device. It goes on whatever the computer does"""
        s, end = self.sim, self.n + n
        while self.n < end:
            stop = end
            while self.at < len(self.plan):
                at = -int(-self.plan[self.at][0] // CLOCK_NS)
                if at > self.n:
                    stop = min(end, at)
                    break
                self.device = self.plan[self.at][1]
                self.at += 1
            s.ui_in = self.spi | self.ui | self.device
            before = s.uo_out
            self.n += s.quiet(stop - self.n)
            if self.look and s.uo_out != before:
                self.look(s)
