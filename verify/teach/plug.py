"""A device is plugged into the chip. The chip and its host know nothing about it; what it is comes out of the wire."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from teach import R, start  # noqa: E402  (first: it sets the paths)
from design import CHIP, TOP  # noqa: E402
from lesson import Lesson, pulses  # noqa: E402
from lib.board import CLOCK_NS, Board  # noqa: E402
from braavos.bitasm import AsmError  # noqa: E402

PAUSE = 40000                           # ns that the chip gets to take in a lesson


class Socket(Board):
    """The chip with four wires. A device puts [(ns, levels of W0 to W2)] on them"""

    def __init__(self, weak=False):
        self.level, self.plan, self.out, self.last = [0, 0, 0], [], [], None
        self.foul = []                  # wires driven that nobody allowed
        self.allowed = 0
        super().__init__(CHIP, TOP, uio_in=0xF0, ena=1)
        self.names = start(self, weak)

    def clock(self, n=1):
        """The wires are looked at, and changed, on both edges of the clock: this chip's pins know half clocks"""
        s = self.sim
        s.ui_in = self.spi | self.ui
        for _ in range(n):
            for level in (1, 0):
                now = self.ns + (0 if level else CLOCK_NS / 2)
                self.device(now)
                s.edge(level)
                self.look(now)
            self.n += 1

    def device(self, now):
        if self.plan and self.plan[0][0] <= now:
            while self.plan and self.plan[0][0] <= now:
                self.level = self.plan.pop(0)[1]
            self.sim.uio_in = 0xF0 | self.level[0] | self.level[1] << 1 | self.level[2] << 2

    def look(self, now):
        oe, v = self.sim.uio_oe, self.sim.uio_out
        if (oe, v) == self.last:
            return
        self.last = oe, v
        if oe & ~self.allowed:
            self.foul.append((now, oe))
        levels = tuple(v >> i & 1 if oe >> i & 1 else None for i in (1, 2, 3))
        if not self.out or self.out[-1][1] != levels:
            self.out.append((now, levels))

    def play(self, events, after=0.0):
        """The device does this from now on; returns when it is over"""
        t = self.ns + after
        self.plan = [(t + x, v) for x, v in events]
        self.clock(int((after + (events[-1][0] if events else 0)) / CLOCK_NS) + 2)

    def teach(self, words, rest):
        """A lesson, and then the wires as they rest in the protocol that was taught"""
        edges, end = pulses(words)
        self.play([(t, (v, *rest[1:])) for t, v in edges] + [(end, rest)])
        self.clock(int(PAUSE / CLOCK_NS))

    def learned(self):
        return self.read(R.SRAM_BASE + self.names["GOOD"])

    def heard(self, most=64):
        """A bad lesson can flood the mailbox, so a host must not read until it is empty"""
        out = []
        while len(out) < most and self.read(R.glob(R.MBOX_STAT)) & 0x80:
            out.append(self.read(R.glob(R.MBOX)))
        return out

    def say(self, words):
        for w in words:
            while self.read(R.glob(R.MBOX_STAT)) & 7 > 3:
                pass
            self.write(R.glob(R.MBOX), w)

    def sent(self, since):
        """Edges of W1 to W3 from this moment on, and the levels before it"""
        before = [now for t, now in self.out if t <= since][-1]
        waves = []
        for i in range(3):
            last, wave = before[i], []
            for t, now in self.out:
                if t > since and now[i] != last:
                    last = now[i]
                    wave.append((t, last))
            waves.append(wave)
        return before, waves


class Loaded(Socket):
    """For comparison: the host knows the device and loads the same program itself, afresh for every message. No byte-engine takes part"""

    def __init__(self):
        super().__init__()
        self.write(R.glob(R.G_CTRL), 0x210)
        self.words = [0] * 8

    def teach(self, words, rest):
        self.words = words
        self.play([(0, rest)])

    def fresh(self):
        w, one = self.words, R.eng(1, 0)
        n, own = w[0] & 0xFF, [0, 1, 2, 3, 9, 9, 9, 9]
        self.write(one, [0])
        for i in range(4):
            self.write(R.glob(R.G_PINSEL) + (1, 2, 3, R.uo(1))[i], [0])
        self.write(0x4020, [0xC000])            # pull, to empty the queue
        self.write(one + R.E_START, [0, 0, 1])
        self.write(one, [1])
        self.clock(20)
        self.write(one, [0])
        for _ in range(4):
            self.read(one + R.E_RXFIFO)
        see = [own[w[8] >> 4 * i & 7] for i in range(4)]
        self.write(0x4020, w[10:10 + n])
        self.write(one + R.E_START, [0, *w[1:7], R.lane_in(*see[:2]), R.lane_in(*see[2:]), w[7] >> 4 & 15])
        self.write(one + R.E_PC, [w[7] & 15])
        for i in range(4):
            d = w[9] >> 4 * i & 7
            self.write(R.glob(R.G_PINSEL) + (1, 2, 3, R.uo(1))[i], [0x10 | d if d & 4 else 0])
        if not w[7] >> 8 & 7:
            self.write(one, [1])

    def heard(self):
        out, most = [], self.words[7] >> 12 or 99
        while len(out) < most and self.read(R.eng(1, R.E_STATUS)) & 0x20:
            out.append(self.read(R.eng(1, R.E_RXFIFO)))
        return out

    def say(self, words):
        self.write(R.eng(1, R.E_TXFIFO), words[:1])
        for w in words[1:4]:
            self.write(R.eng(1, R.E_TXFIFO), [w])
        self.write(R.eng(1, 0), [1])
        for w in words[4:]:
            self.write(R.eng(1, R.E_TXFIFO), [w])


def talk(b, p, lesson, r):
    """One message. None if it is right, else what is wrong"""
    bits, answer = p.message(r), p.message(r)
    if p.dir == "rx":
        b.play(p.wave(bits, r), 3 * p.period)
        b.clock(int(3 * p.period / CLOCK_NS) + 300)
        got = lesson.got(b.heard())
        return None if got == bits else f"{len(got)} bits" if len(got) != len(bits) else "wrong bits"
    since, long = b.ns, 1.6 * (len(p.wave(bits, r)) and p.wave(bits, r)[-1][0]) + 12 * p.period
    if p.dir == "tx":
        b.say(lesson.send(bits))
        b.clock(int(long / CLOCK_NS) + 600)
        want = bits
    else:
        b.say(lesson.send(answer))
        b.clock(400)
        b.play(p.wave(bits, r), 3 * p.period)
        b.clock(int((p.width + 8) * p.period / CLOCK_NS) + 600)
        got = lesson.got(b.heard())
        if got != bits:
            return f"question: {len(got)} bits" if len(got) != len(bits) else "question: wrong bits"
        want = answer
    before, waves = b.sent(since)
    wire = 1 if p.lanes > 1 else 0          # a data wire beside a clock may rest where it likes
    if before[wire] != p.rest[wire]:
        return f"at rest {before}"
    if wire:
        waves[0].insert(0, (0.0, before[0]))
        waves[2].insert(0, (0.0, before[2]))
    return p.judge(want, *waves)


def visit(b, p, r, messages=3, teach=True):
    """A device comes, says how it speaks, and speaks. The mistakes, one entry for each message"""
    try:
        lesson = Lesson(p)
    except (ValueError, AsmError) as e:                         # AsmError: longer than 32 instructions
        return [f"no program: {e}"] * messages
    b.allowed = 0xE
    if teach:
        before = b.learned()
        b.teach(lesson.words, p.rest)
        if not isinstance(b, Loaded) and b.learned() != before + 1 & 0xFFFF:
            return ["lesson not understood"] * messages
    else:
        b.play([(0, p.rest)])
    b.heard()
    out = []
    for _ in range(messages):
        if isinstance(b, Loaded):
            b.fresh()
        out.append(talk(b, p, lesson, r))
    return out
