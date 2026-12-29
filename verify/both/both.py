"""Two chips talk both ways at once over one wire, each in any protocol.

If both ends drive a wire through a resistor of the wire's own size, it carries the sum of the two, and what an end hears of the other is the sum less its
own part. Taking that away needs no circuit inside the chip: the pin beside the one that sends puts out the opposite (a setting of the engine), and two
resistors add it to the wire at a third pin. What is left there is the other end's signal alone, a third of the supply high around the middle.

        SEND --- 100 ohm ---+---------- the wire ----------+--- 100 ohm --- SEND
                            1k                             1k
        HEAR ---------------+                              +--------------- HEAR
                           2.2k                           2.2k
        NOT SEND -----------+                              +----------- NOT SEND

  engine 1   sends one protocol
  engine 2   hears another one at the same time"""

import math
import os
import random
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach")]

import teach  # noqa: E402,F401  (first: it sets the paths)
from braavos.bitasm import assemble  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from lesson import Lesson  # noqa: E402
from lib.board import CLOCK_NS, Board, R  # noqa: E402

SEND, NOT, HEAR, OWN, GO = R.uio(1), R.uio(2), R.uio(3), R.uo(1), R.ui(0)
STEP = CLOCK_NS / 4


def sender(p):
    """The program that sends p, with the opposite level on the neighbour lane, and waiting for GO. (words, settings)"""
    p.dir = "tx"
    s = Lesson(p)
    lines = []
    for x in s.lines:
        for v in "01":
            x = x.replace(f"set l0={v}", f"set l0={v} l1={1 - int(v)}")
        lines.append(x.replace("out l1", "out l2"))
    lines.insert(2 if lines[1] == "nop [7]" else 1, "wait rise l3")
    prog, w = assemble("\n".join(lines)), s.words
    levels = p.idle | 2 - 2 * p.idle | 12
    return s, prog.words, [0, prog.wrap_target << 8 | prog.wrap, *w[2:6], R.lane_cfg({i: {"oe"} for i in range(3)}), R.lane_in(SEND, SEND), R.lane_in(OWN, GO),
                           R.SS_DIFF | w[7] >> 4 & 15], levels


def listener(p):
    p.dir = "rx"
    s = Lesson(p)
    w = s.words
    return s, w[10:-2], [0, *w[1:7], R.lane_in(HEAR, HEAR), R.lane_in(HEAR, HEAR), w[7] >> 4 & 15], w[7] & 15


class Wire:
    """A wire without losses but `loss` a pass, `z` ohm, 5 ns a metre, and at each end the four resistors. Steps of a quarter of a clock"""

    def __init__(self, metres=2.0, z=100.0, rs=(100.0, 100.0), ra=(1e3, 1e3), rb=(2.2e3, 2.2e3), pf=7.0, loss=1.0, limits=(0.5, 0.5), noise=0.0, late=0, seed=0, plain=False, trim=(3300.0, 10e3)):
        n = max(1, round(metres * 5 / STEP))
        self.way = [deque([0.0] * n), deque([0.0] * n)]          # what is on its way to end 0 and to end 1
        self.z, self.rs, self.loss, self.limits, self.noise, self.late, self.r = z, rs, loss, limits, noise, late, random.Random(seed)
        self.ga, self.gb = [1 / x for x in ra], [0.0 if plain else 1 / x for x in rb]
        self.trim, self.pf = [1 / x for x in trim], pf
        self.s, self.last, self.waves, self.t = [0.0, 0.0], [[0, 0], [0, 0]], [[], []], 0.0

    def step(self, drive):
        """drive: the levels of (SEND, NOT, and the two pins that trim, None if not driven) at both ends"""
        out = []
        for e in (0, 1):
            up, no, *trim = drive[e]
            if self.late:                                       # NOT comes a quarter of a clock behind SEND, or before it
                up, self.last[e][0], no, self.last[e][1] = up if self.late > 0 else self.last[e][0], up, no if self.late < 0 else self.last[e][1], no
            a, b, gs, come = self.ga[e], self.gb[e], 1 / self.rs[e], self.way[e].popleft()
            into, all_ = b * no, a + b                          # what the other resistors at HEAR bring, and all of them together
            for x, g in zip(trim, self.trim):
                if x is not None:
                    into, all_ = into + x * g, all_ + g
            level = (gs * up + 2 * come / self.z + a * into / all_) / (gs + 1 / self.z + a - a * a / all_)
            out.append((level - come) * self.loss)
            self.s[e] += (1 - math.exp(-STEP * all_ / (self.pf * 1e-3))) * ((a * level + into) / all_ - self.s[e])
        self.way[1].append(out[0])
        self.way[0].append(out[1])
        self.t += STEP

    def heard(self, e):
        v = self.s[e] + (self.r.gauss(0, self.noise) if self.noise else 0)
        return int(v > self.limits[e])


class Two(Wire):
    """For comparison: two wires, one each way, without any resistors"""

    def step(self, drive):
        for e in (0, 1):
            self.s[e] = self.way[e].popleft()
            self.way[e].append(drive[1 - e][0])
        self.t += STEP


class End(Board):
    """One of the two chips; `slow`: its clock is that much slower"""

    def __init__(self, send, hear, slow=0.0):
        super().__init__(CHIP, TOP, uio_in=0xF0, ena=1)
        self.other = self.wire = None
        self.tick, self.t, self.led, self.fire = CLOCK_NS * (1 + slow), 0.0, False, None
        self.send, self.hear, self.pair, self.edges = send, hear, (0, 1, None, None), []
        for pin, lane in ((1, 0), (2, 1), (OWN, 2)):
            self.write(R.glob(R.G_PINSEL) + pin, [R.pinsel(1, lane)])
        self.fresh()
        self.every_clock.append(self.wires)

    def fresh(self):
        """Both engines at the beginning of their programs with empty queues"""
        for e, (_, words, settings, levels) in ((1, self.send), (2, self.hear)):
            at = R.eng(e, 0)
            self.write(at, [0])
            self.write(R.BANK_BASE + 32 * e, assemble("pull").words)
            self.write(at + R.E_START, [0, 0, 1])
            self.write(at, [1])
            self.clock(20)
            self.write(at, [0])
            for _ in range(4):
                self.read(at + R.E_RXFIFO)
            self.write(R.BANK_BASE + 32 * e, words)
            self.write(at + R.E_START, settings)
            self.write(at + R.E_PC, [levels])
        self.write(R.eng(2, 0), [1])

    def wires(self, s):
        self.t += self.tick
        v = s.uio_out
        self.pair = v >> 1 & 1, v >> 2 & 1, *(v >> i & 1 if s.uio_oe >> i & 1 else None for i in (4, 5))
        self.ui = int(self.fire is not None and self.fire <= self.t < self.fire + 100)
        if self.wire:
            if not self.led:
                self.other.led = True
                while self.other.t < self.t:
                    self.other.clock()
                self.other.led = False
            now = min(self.t, self.other.t)
            while self.wire.t < now:
                self.wire.step((self.wire.ends[0].pair, self.wire.ends[1].pair))
            up = self.wire.heard(self.wire.ends.index(self))
            if not self.edges or self.edges[-1][1] != up:
                self.edges.append((self.t, up))
            s.uio_in = s.uio_in & ~8 | up << 3

    def load(self, bits):
        """A message is ready; it goes out at GO"""
        ws = self.send[0].send(bits)
        assert len(ws) <= 4
        for w in ws:
            self.write(R.eng(1, R.E_TXFIFO), [w])
        self.write(R.eng(1, 0), [1])
        return self.t + 20 * self.send[0].tick * CLOCK_NS + 500      # from then on it is waiting

    def got(self):
        out = []
        while len(out) < (self.hear[0].listen or 5) and self.read(R.eng(2, R.E_STATUS)) & 0x20:
            out.append(self.read(R.eng(2, R.E_RXFIFO)))
        return self.hear[0].got(out)


def connect(a, b, wire):
    a.other, b.other, wire.ends = b, a, (a, b)
    a.t = b.t = wire.t = 0.0
    a.wire = b.wire = wire
    a.clock(2000 + int(20 * len(wire.way[0]) / 4))
    return a, b
