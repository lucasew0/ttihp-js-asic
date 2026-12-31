"""A computer with its own clock, at the end of real wires.

A `Computer` turns a message into edges on SCK, CS_n and MOSI and moments at which it looks at MISO, all in ns. `Wire` carries them to the chip and back:
each way takes its time, a little different for each edge, and the chip samples when its own clock says so. Then the bytes that the computer has read
are what MISO was at those moments."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../fuzz")]

from lib.board import R  # noqa: E402,F401
from design import CHIP, TOP  # noqa: E402
from lib.sim import Sim  # noqa: E402

T = 1000 / 60                                   # ns of a chip clock
SCK, CSN, MOSI = 7, 6, 5
PADS = 20                                       # ns there and back, worst case of tinytapeout.com/specs/gpio
APART = 2                                       # ns between two pins, same page


class Computer:
    """An SPI master with a steady clock. `period`: of SCK, ns. `look`: ns after SCK fell at which MISO is taken (None: when SCK rises).
    `mode`: 0 or 3. `frames`: CS_n goes up after every so many bits, as ARM's PL022 does it by itself in mode 0. `cut`: stops after so many edges of SCK"""

    def __init__(self, period, look=None, mode=0, frames=0, lead=None, trail=None, rest=None, settle=0):
        self.p, self.mode, self.frames = period, mode, frames
        self.look = period / 2 if look is None else look
        self.lead, self.trail, self.rest, self.settle = (period / 2 if v is None else v for v in (lead, trail, rest, settle))

    def message(self, data, t, cut=None):
        """([(ns, pin, level)], [ns at which MISO is taken], ns at which the next message may begin); t: ns"""
        h, idle = self.p / 2, self.mode == 3
        out, looks, n = [(t, SCK, int(idle)), (t + 3 * T, CSN, 0)], [], 0      # SCK rests first, long before CS_n falls
        t += 3 * T
        t += self.lead - h                      # the first bit's low half ends `lead` after CS_n
        fell = t
        bits = [v >> i & 1 for v in data for i in range(7, -1, -1)]
        for i, b in enumerate(bits):
            if self.frames and i and i % self.frames == 0:
                out += [(t, CSN, 1), (t + 2 * h, CSN, 0)]
                t += 3 * h
                fell = t
            if cut is not None and n >= cut:
                break
            if i or idle:
                out.append((t if i or not idle else max(t, out[1][0]), SCK, 0))
            out.append((max(t, out[1][0]), MOSI, b))
            fell = t
            looks.append(fell + self.look)
            t += h
            out.append((t, SCK, 1))
            t += h
            n += 1
        rose = t - h
        if not idle:
            out.append((t, SCK, 0))
        t = rose + max(self.trail, h)
        out.append((t, CSN, 1))
        return out, looks, max(t + self.rest, looks[-1] if looks else 0)


class Wire:
    """The chip, reached through pads. `phase`: ns from the computer's zero to the chip's first clock edge. `delay`: ns there and back"""

    def __init__(self, phase=0.0, delay=PADS, apart=APART, seed=1, files=CHIP, before=()):
        self.sim, self.rng = Sim(files, TOP), random.Random(seed)
        self.there, self.back, self.apart = delay / 2, delay / 2, apart
        self.ui, self.k, self.phase = 1 << CSN, 0, phase
        self.miso, self.under_way = [(-1e9, 0)], []
        self.each = list(before)
        self.sim.ena, self.sim.uio_in, self.sim.ui_in, self.sim.rst_n = 1, 255, self.ui, 0
        for _ in range(10):
            self.sim.clock()
        self.sim.rst_n = 1
        for _ in range(5):
            self.sim.clock()
        self.now = 100.0

    def run(self, edges, until):
        """Clocks the chip to `until`. An edge takes `there` less up to `apart`, each one its own"""
        self.under_way = sorted(self.under_way + [(t + self.there - self.rng.uniform(0, self.apart), i, pin, v) for i, (t, pin, v) in enumerate(edges)])
        came, j = self.under_way, 0
        while (t := self.phase + self.k * T) < until:
            while j < len(came) and came[j][0] <= t:
                _, _, pin, v = came[j]
                self.ui = self.ui & ~(1 << pin) | v << pin
                j += 1
            self.sim.ui_in = self.ui
            self.sim.clock()
            for f in self.each:
                f(self.sim)
            self.k += 1
            v = self.sim.uo_out >> 7
            if v != self.miso[-1][1]:
                self.miso.append((t + self.back, v))
        del came[:j]

    def at(self, t):
        assert self.phase + self.k * T + self.back >= t
        return next(v for s, v in reversed(self.miso) if s <= t)

    def talk(self, computer, data, cut=None):
        edges, looks, end = computer.message(data, self.now, cut)
        self.run(edges, end)
        bits = [self.at(t) for t in looks]
        self.now = end
        if len(self.miso) > 4000:
            self.miso = self.miso[-2000:]
        return [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 7, 8)]


def write(addr, words):
    return [2, addr >> 8, addr & 255] + [b for w in words for b in (w >> 8, w & 255)]


def words(answer):
    return [answer[i] << 8 | answer[i + 1] for i in range(4, len(answer) - 1, 2)]


def read(wire, computer, addr, n=1):
    return words(wire.talk(computer, [getattr(computer, "command", 3), addr >> 8, addr & 255, 0] + [0] * (2 * n)))


SLOW = dict(period=40 * T)                      # a computer that takes its time: the judge


class Ragged(Computer):
    """Keeps to window.py's rules and to nothing else: every time as short as allowed, or a little longer, or a long pause; and between the messages it
    talks to another chip on the same SCK and MOSI. `rules`: in chip clocks"""

    def __init__(self, rules, rng):
        self.r, self.rng = {k: v * T for k, v in rules.items()}, rng
        self.last = -1e9, -1e9                  # when SCK fell and when MOSI may move again

    def message(self, data, t, cut=None):
        r, rng = self.r, self.rng
        more = lambda: rng.choice([0, 0, 0, rng.uniform(0, T), rng.uniform(0, T), 9 * T * (rng.random() < 0.02)])
        out, down, (fell, kept), begin = [], t + more(), self.last, t
        out.append((down, CSN, 0))
        for i, b in enumerate(v >> i & 1 for v in data for i in range(7, -1, -1)):
            rise = max(fell + r["low"], down + r["lead"], kept + r["setup"]) + more()
            early, late = max(kept, fell - T, begin), rise - r["setup"]
            out += [(rng.choice([early, late, late, rng.uniform(early, late)]), MOSI, b), (rise, SCK, 1)]
            kept, fell = rise + r["hold"], rise + r["high"] + more()
            out.append((fell, SCK, 0))
        up = rise + r["trail"] + more() + rng.choice([0, 0, r["high"] + r["low"]])
        out.append((up, CSN, 1))
        t = max(up + r["leave"], fell + r["low"]) + more()
        again = up + r["rest"]
        for _ in range(rng.randrange(3)):       # SCK for another chip
            out += [(t, SCK, 1), (t + r["high"], SCK, 0)]
            fell, kept = t + r["high"], t + r["hold"]
            again, t = max(again, t + r["quiet"]), fell + r["low"] + more()
        self.last = fell, kept
        return out, [], again


def ragged(rules, seed, messages=40):
    """Words that a computer on the very limits has written wrong. `rules` may leave out those for other chips on the same wires"""
    rng = random.Random(seed)
    wire, limits, judge = Wire(phase=rng.uniform(0, T), apart=T / 4, seed=seed), Ragged({"quiet": 1.25, "leave": .25, **rules}, rng), Computer(**SLOW)
    want = {}
    for _ in range(messages):
        a, w = rng.randrange(400), [rng.getrandbits(16) for _ in range(rng.randrange(1, 5))]
        wire.talk(limits, write(a, w))
        want.update({a + i: x for i, x in enumerate(w)})
    wire.now += 100 * T
    return sum(read(wire, judge, a) != [x] for a, x in want.items())


def exchange(wire, computer, rng, rounds=3, n=12):
    """(words written wrong, words read wrong) of a few messages"""
    judge, bad_w, bad_r = Computer(**SLOW), 0, 0
    for _ in range(rounds):
        a, w = rng.randrange(480), [rng.getrandbits(16) for _ in range(n)]
        wire.talk(computer, write(a, w))
        bad_w += sum(x != y for x, y in zip(w, read(wire, judge, a, n)))
        wire.talk(judge, write(a, w))
        bad_r += sum(x != y for x, y in zip(w, read(wire, computer, a, n)))
        bad_r += read(wire, computer, 0x8081) != [0xC401]
    return bad_w, bad_r


def table(period, look, phases=12, delay=PADS, rounds=3, **k):
    """Share of the chip clock's phases at which writing and reading are right"""
    w = r = 0
    for i in range(phases):
        a, b = exchange(Wire(phase=i * T / phases, delay=delay, seed=i), Computer(period, look, **k), random.Random(i), rounds)
        w, r = w + (not a), r + (not b)
    return w, r


if __name__ == "__main__":
    print("of 12 phases of the chip's clock: writing right, reading right")
    for name, look in (("MISO taken when SCK rises", 0.5), ("when SCK falls again", 1.0), ("at the next rise", 1.5)):
        for delay in (0, 10, 20):
            print(f"{name:28} pads {delay:2} ns  " + "  ".join(f"clk/{d}: {w:2} {r:2}" for d in (3, 4, 5, 6, 8, 10, 12) for w, r in [table(d * T, look * d * T, delay=delay)]))
