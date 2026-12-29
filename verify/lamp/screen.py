"""A phone's screen, two diodes on it, and the pins behind them. What is not known is drawn anew for every try.

A pin that was let go is a capacitor (diode, pad and wire) that the current of the diode fills. There is no measurement of our own behind
the numbers. Told by others of a common red diode: 0.1 uA when it looks at an overcast sky (element14), over 20 uA in the sun (Analog Devices), 50 pF
with its wires (hackaday.io). A phone at full brightness is some 5 to 10 times darker than that sky, so about 10 to 20 nA."""

import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lamp import DIODES, LOOK, PICTURE, squares, start  # noqa: E402  (first: it sets the paths)
from design import CHIP, TOP  # noqa: E402
from lib.board import CLOCK_NS, Board  # noqa: E402
from plug import Socket  # noqa: E402
import teach  # noqa: E402

PAUSE = 1000.0                          # ms without a change: a new lesson begins
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("signed", "lock")]
import lock  # noqa: E402
from signed import CHIP_KEY  # noqa: E402

VDD, EYES = 3.3, sum(1 << d for d in DIODES)
REAL = 1 / 60 / (PICTURE * CLOCK_NS * 1e-9)     # how much faster than a real screen the simulation runs when `slow` is 1


class Room:
    """One phone, one pair of diodes, one evening"""

    def __init__(self, seed, **known):
        r = self.r = random.Random(seed)
        self.white = math.exp(r.uniform(math.log(8), math.log(80)))   # nA that the better diode makes over the white square
        self.uneven = r.uniform(0.6, 1)                         # the other one
        self.black = 1 / r.uniform(300, 2000)                   # of white
        self.beside = r.uniform(0, 0.05)                        # light of the other square that gets here
        self.room = r.uniform(0, 0.5)                           # nA from the lamp in the room, held close
        self.leak = r.uniform(-1, 1), r.uniform(-1, 1)          # nA of the pins
        self.pf = r.uniform(25, 60), r.uniform(25, 60)
        self.level = r.uniform(0.42, 0.58)                      # of the supply, where a pin changes its mind
        self.slowness = r.choice([0.2, 0.5, 3, 6])              # ms, the time constant of the screen
        self.dimming = r.choice([None, (240, 0.9), (480, 0.8)]) # the screen goes dark so often a second, and is lit for this share of the time
        self.pictures = 3                                       # for a bit
        self.lost = 0.01                                        # share of the pictures that the page misses, so that the last one stays
        self.rate = 60
        self.shades = 1, 0.2, 0.04                              # of white, one showing after the other
        for k, v in known.items():
            assert hasattr(self, k), k
            setattr(self, k, v)

    def show(self, states):
        """[(ms, squares)] for one state after the other"""
        out, t = [], 0.0
        for s in states:
            for _ in range(self.pictures):
                while self.r.random() < self.lost:
                    t += 1000 / self.rate
                if not out or out[-1][1] != s:
                    out.append((t, s))
                t += 1000 / self.rate
        return out, t


class Held(Socket):
    """The chip, held against the screen. `slow` 1: everything about light 1,000 times faster than it is, 1000: as it is. `maker`: a key; then the chip
    has the lock of idea 69, and the page shows lessons with that signature"""

    def __init__(self, room, slow=1, look=LOOK, maker=None):
        Board.__init__(self, CHIP, TOP, uio_in=0xC0, ena=1)
        self.room, self.slow, self.shown = room, slow, (0, 0)
        self.maker = maker
        first = (lambda b: lock.start(b, CHIP_KEY)) if maker else teach.start
        self.names, self.level, self.plan, self.out, self.foul, self.allowed = start(self, slow, look, first), [0, 0, 0], [], [], [], 0
        self.light, self.volt, self.shade = [0.0, 0.0], [0.0, 0.0], 1
        self.every_clock.append(self.wires)

    def wires(self, s):
        """While the device talks the page stands still"""
        super().wires(s)
        self.foul = [(t, oe) for t, oe in self.foul if oe & ~self.allowed & ~EYES]
        s.uio_in = s.uio_in & ~EYES | sum(1 << d for d, v in zip(DIODES, self.shown) if v and not s.uio_oe >> d & 1)

    def watch_screen(self, plan, end, step=4):
        """The page shows [(ms, squares)]. Only light matters here, so many clocks are done in one go"""
        s, room, fast = self.sim, self.room, REAL / self.slow
        step *= self.slow
        ms = step * CLOCK_NS * 1e-6 * fast                      # of the real screen's time
        keep = math.exp(-ms / room.slowness)
        fill = [ms * 1e-3 * 1e-9 / (c * 1e-12) for c in room.pf]        # volts for a nA in a step
        white = room.white, room.white * room.uneven
        plan, t = list(plan), 0.0
        s.ui_in = self.spi | self.ui
        rest = s.uio_in & ~EYES
        while t < end:
            while plan and plan[0][0] <= t:
                self.shown = plan.pop(0)[1]
            lit = 1.0
            if room.dimming:
                lit = float(t * room.dimming[0] / 1000 % 1 < room.dimming[1])
            oe, pins = s.uio_oe, rest
            for i, d in enumerate(DIODES):
                new = self.shown[i] * self.shade
                self.light[i] = new + (self.light[i] - new) * keep
                if oe >> d & 1:
                    self.volt[i] = 0.0
                    continue
                both = self.light[i] + room.beside * self.light[1 - i]
                i_na = white[i] * lit * (both + room.black) + room.room + room.leak[i]
                self.volt[i] = min(VDD, max(0.0, self.volt[i] + i_na * fill[i]))
                if self.volt[i] > VDD * room.level:
                    pins |= 1 << d
            s.uio_in = pins
            s.clocks(step)
            self.n += step
            t += ms

    def teach(self, words, rest):
        """The page shows the lesson again and again, each time in another shade of white. The device is there already and rests"""
        self.play([(0, rest)])
        if self.maker:
            words = lock.sign(self.maker, words)
        before, self.shows, self.took = self.learned(), 0, 0.0
        for shade in self.room.shades:
            plan, end = self.room.show(squares(words, self.shown))
            self.shade, self.shows = shade, self.shows + 1
            self.took += PAUSE + end
            self.watch_screen([(PAUSE + t, s) for t, s in plan], PAUSE + end + 60)
            if self.maker:                                      # a millisecond, but light is faster here
                self.clock(60000)
            if self.learned() != before:
                break

    def teach_recorded(self, rest, seen, end):
        """[[ms, light of the first square, of the second]] as a browser has shown it"""
        self.play([(0, rest)])
        before, self.shade, first = self.learned(), 1, seen[0][0]
        self.watch_screen([(t - first, (a, b)) for t, a, b in seen], end - first)
        return self.learned() - before
