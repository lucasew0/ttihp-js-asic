"""What is wrong with this wire? The curves of scope.py in volts (parts of the supply), and a word for them.

First, once for a board, the chip holds the wire low and high itself and learns at which level its pin SENSE changes, up and down. Then three pictures of the
device's wire: at any moment (how high, how low), and from its rising edge on, as fast as it takes (how slowly it rises)."""

import math

from copper import R1, RD, RS
from scope import CLOCK_NS, STEPS, TURN

SLOW = [(4 * k + 3) / TURN for k in range(STEPS)]
WORDS = "fine", "flat", "high too low", "low too high", "rises too slowly", "rises slowly"
LINE = 0.45, 0.75                       # part of the shortest pulse in which the wire rises to 90 %; what is measured can be 40 % off, so between them nothing is sure


def mixed(wire, mean, slow):
    """The voltage at SENSE: `mean` is the wire's average, which is all that the capacitor sees of it"""
    steady = (slow * (RS + RD) + mean * R1) / (R1 + RS + RD)
    return (wire / RS + steady / RD) / (1 / RS + 1 / RD)


class Doctor:
    def __init__(self, scope, trust=False):
        """`trust`: (control) believe that the pin changes at half the supply, instead of measuring it"""
        self.s = scope
        limits = {}
        for down in (False, True):
            found = []
            for v, name in enumerate(("low", "high")):
                p = scope.curve("free", chip=name, down=down)
                k = next((k for k in range(STEPS) if p.once[k]), STEPS)
                a, b = SLOW[max(k - 1, 0)], SLOW[min(k, STEPS - 1)]
                found.append(mixed(v, v, (a + b) / 2))
            limits[down] = sum(found) / 2
        self.up, self.down = (0.5, 0.5) if trust else (limits[False], limits[True])
        t = self.top(scope.curve("rise", chip="both"), 0.5)
        self.lag = 1.0                                          # how slowly SENSE follows the wire, ns
        self.lag = self.tau(t, CLOCK_NS, 0.0, [1.0])

    def level(self, k, mean, limit):
        """The wire's voltage that is just seen at step k"""
        return (limit * (1 / RS + 1 / RD) - (SLOW[k] * (RS + RD) + mean * R1) / (R1 + RS + RD) / RD) * RS

    def top(self, p, mean):
        """The highest voltage seen at each of the 64 moments: up to the first step at which the wire was seen above the level at all"""
        return [self.before(next((k for k in range(STEPS) if p.once[k] >> i & 1), STEPS), mean, self.up) for i in range(64)]

    def bottom(self, p, mean):
        """The lowest: from the last step on at which it was not always seen above. (Something rare, a bit that is seldom 0, may be missing at some steps)"""
        return [self.before(next((k + 1 for k in range(STEPS)[::-1] if not p.always[k] >> i & 1), 0), mean, self.down) for i in range(64)]

    def before(self, k, mean, limit):
        a, b = self.level(max(k - 1, 0), mean, limit), self.level(min(k, STEPS - 1), mean, limit)
        return (a + b) / 2

    def look(self, pulse):
        """`pulse`: the shortest one of the device's protocol, ns -> dict(word, high, low, tau in ns or None)"""
        free = self.s.curve("free", div=max(1, min(60, round(pulse / 1000 * 7))))
        mean = 0.5
        for _ in range(3):
            high, low = max(self.top(free, mean)), min(self.bottom(free, mean))
            mean = (high + low) / 2
        out = dict(word=None, high=high, low=low, tau=None, picture=free)
        if high - low < 0.2:
            return out | dict(word="flat")
        for div in (1, 4, 16, 64):
            p = self.s.curve("rise", div=div)
            if p is None:                                       # the pin LOOK never sees it change
                break
            t = self.top(p, mean)
            out |= dict(picture=p)
            if div == 64 or sorted(t)[-8] > high - 0.06:
                out |= dict(tau=self.tau(t, p.tick, low))
                break
        # (a wire that hardly gets above the middle does not start the picture at its edge, so nothing can be said about how slowly it rises)
        if out["tau"] is not None and high > 0.65 and 2.3 * out["tau"] > LINE[0] * pulse:
            return out | dict(word="rises too slowly" if 2.3 * out["tau"] > LINE[1] * pulse else "rises slowly")
        return out | dict(word="low too high" if low > 0.2 else "high too low" if high < 0.8 else "fine")

    def tau(self, t, tick, low, ends=None):
        """The time in which the wire comes nearer to its end by a factor of e: that of the curve which fits best, seen through the resistors at SENSE.
        When it began to rise is not known, because LOOK sees it only half way up.
        `ends`: where it may end, if that is known"""
        last, best = sorted(t[48:])[8], (math.inf, 0)
        n = next((i for i, v in enumerate(t) if v > last - 0.04), 63) + 6
        looks = range(0, min(n, 64), 1 + n // 24)
        ends = ends or [last] + [last + 0.05 * k for k in range(1, 8) if last + 0.05 * k < 1.04]         # perhaps it would go on rising
        for k in range(75):
            tau = 10 * 1.12 ** k
            a, b = (tau, self.lag * 1.0001 if abs(tau - self.lag) > 1e-3 * tau else tau * 1.01)
            for j in range(40):
                begin = (a + b) * j / 12
                rest = [(a * math.exp(-(i * tick + begin) / a) - b * math.exp(-(i * tick + begin) / b)) / (a - b) for i in looks]
                for end in ends:
                    miss = 0.0
                    for i, x in zip(looks, rest):
                        miss += (end - (end - low) * x - t[i]) ** 2
                        if miss > best[0]:
                            break
                    best = min(best, (miss, tau))
        return best[1]
