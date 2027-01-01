"""python fine/ruler.py [CABLE...]: how long is a cable, from a chip whose clock is 1.7 m long?

The chip speaks any protocol through 200 ohm into a cable, as in span/. Each message begins with an edge; an engine waits for it and then looks 64 times, once a
clock, at the cable's near end as it was STEPS cells ago. 64 settings, 64 messages. The same for the chip's own pin: the moment when the edge left.
Before that the chip lets the delay swing and counts it against its clock, so it knows how long its own cells are, today and here.
The byte-engine writes down the numbers, the host works out the length."""

import math
import random
import statistics
import sys

import conftest  # noqa: F401
from line import CELL, Level, Line
from made_up import Protocol
from lesson import Lesson
from span import EAR, SENSE, Cable, R
from plug import Loaded
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm

CLOCK = 1e3 / 60
LISTEN = EAR[:EAR.index("       ld x", EAR.index("wait rise"))] + ".wrap_target\n       in l1\n.wrap\n"       # as span/, but then a look at every single clock until it is stopped
LOOKS, WORDS = 16, 4
NONE = WORDS * LOOKS + 1                # no answer in the time
SETTINGS = (63, 62, 61, 59, 55, 47)     # everything, and everything without one part (the largest, 32, would leave a swing too fast to count)
COPY = R.uo(5)                          # the same lane once more on an output that nobody needs: inside the chip it is seen before it has left
SWINGS, TABLE = 512, 0x100              # there: 6 numbers for the swings, 64 looks at our own pin, 64 at the cable
COUNT = """
   ld x 255
   ld y 255
   wait rise l0
   push
a: wait rise l0
   jmp x-- a
b: wait rise l0
   jmp y-- b
   push
   halt
"""
FIRMWARE = """
        b    main
PIN:    .word 0
DONE:   .word 0
""" + "".join(f"        .word {s}\n" for s in SETTINGS) + f"""
main:   ldi  r6, 0                      ; how long do {SWINGS} swings of each setting take, in clocks?
        ldi  r3, 0
        lui  r3, {TABLE >> 8}           ; r3: where the next number goes
swing:  ld   r2, [r6+3]
        ldi  r1, 0
        lui  r1, 0xC0
        or   r2, r1
        out  r2, LATE
        ldi  r1, 1
        out  r1, CTRL2
        waitev 4
        in   r4, TIMER
        in   r1, RX2
        waitev 4
        in   r5, TIMER
        in   r1, RX2
        sub  r5, r4
        st   r5, [r3+0]
        addi r3, r3, 1
        addi r6, r6, 1
        cmpi r6, {len(SETTINGS)}
        bne  swing
        ldi  r7, 0
        lui  r7, OWN
        st   r7, [r0+PIN]
pin:    ld   r7, [r0+PIN]               ; r7: a pin, 0 to 63 steps ago
step:   out  r7, LATE
        ldi  r1, 1
        out  r1, CTRL0
        ldi  r5, 1                      ; r5: looks of this message, from 1 on, r6: words
        ldi  r6, {WORDS}
        ldi  r4, {NONE}
word:   waitev 1
        in   r1, RX0
        cmpi r4, {NONE}
        bne  have
        cmpi r1, 0
        beq  have
        mov  r4, r5
first:  mov  r2, r1                     ; the first look is the lowest bit
        andi r2, 1
        bne  have
        addi r4, r4, 1
        shri r1, 1
        b    first
have:   addi r5, r5, {LOOKS}
        addi r6, r6, -1
        bne  word
        out  r0, CTRL0                  ; it would listen for ever
        in   r1, RX0
        in   r1, RX0
        in   r1, RX0
        in   r1, RX0
        in   r1, RX0
        st   r4, [r3+0]
        addi r3, r3, 1
        addi r7, r7, 1
        mov  r1, r7
        andi r1, 63
        bne  step
        ld   r1, [r0+PIN]               ; and now the cable
        ldi  r2, 0
        lui  r2, CABLE
        st   r2, [r0+PIN]
        sub  r1, r2
        bne  pin
        ldi  r1, 1
        st   r1, [r0+DONE]
        halt
"""


class Wire(Cable):
    """The cable of span/, but its edges take their time: `rise` ns at the chip, more the farther they have been"""

    def __init__(self, metres, rise=3.0, smear=0.02, **k):
        super().__init__(metres, **k)
        self.rise, self.smear, self.base, self.ramps = rise, smear, 0.0, []

    def edge(self, t, up):
        one, a = 2 * self.metres * self.ns, (1 if up else -1) * self.go
        self.ramps = [x for x in self.ramps if x[0] + x[2] > t - 2000 or self.settle(x)]
        self.ramps.append((t, a, self.rise))
        for k in range(1, 40):
            a *= self.loss ** 2 * self.end * (1 + self.back)
            self.ramps.append((t + k * one, a, math.hypot(self.rise, self.smear * 2 * self.metres * k)))
            a *= self.back / (1 + self.back)
            if abs(a) < 1e-3:
                break

    def settle(self, x):
        self.base += x[1]

    def level_at(self, t):
        v = self.base + sum(a * min(1.0, max(0.0, (t - t0) / rise + 0.5)) for t0, a, rise in self.ramps if t > t0 - rise / 2)
        return int(v > self.limits[1])


class Ruler(Loaded):
    """Speaks a protocol through a cable and hears the cable's near end through the delay"""

    def __init__(self, lesson, cable, line, pads=(0.0, 0.0)):
        """`pads`: how much later than an ideal pin our own one and the cable's come in, ns"""
        self.lesson, self.cable, self.line, self.pads = lesson, cable, line, pads
        self.pin, self.drive, self.own = 2 if lesson.p.lanes > 1 else 1, None, Level()
        super().__init__()
        idle = lesson.p.idle
        own, far = R.late(self.pin, 0) >> 8, R.late(SENSE, 0) >> 8
        code, self.names = basm(FIRMWARE, origin=0, consts=dict(CTRL0=R.eng(0, 0) & 0xFF, CTRL2=R.eng(2, 0) & 0xFF, RX0=R.eng(0, R.E_RXFIFO) & 0xFF, RX2=R.eng(2, R.E_RXFIFO) & 0xFF,
                                                                LATE=R.LATE, TIMER=R.TIMER, OWN=own, CABLE=far))
        self.write(R.SRAM_BASE, code)
        ear = {i: {"inv_in"} if idle else {} for i in range(2)}
        self.setup_engine(0, assemble(LISTEN), div=1, shift=R.shift_cfg(tx_bits=0, rx_bits=16, tx_lsb=True, rx_lsb=True, autopull=False, autopush=True),
                          lanecfg=R.lane_cfg(ear), lanein0=R.lane_in(COPY, R.LATE_PIN))
        self.setup_engine(2, assemble(COUNT), div=1, lanein0=R.lane_in(R.LATE_PIN))

    def wires(self, s):
        super().wires(s)
        up = s.uio_out >> self.pin & 1 if s.uio_oe >> self.pin & 1 else self.drive
        if up is not None and up != self.drive:
            if self.drive is None:
                self.cable.base = float(up)
            else:
                self.cable.edge(self.ns + 5, up)
            self.own.put(self.ns + 5, up)
            self.drive = up
        s.uio_in = s.uio_in & ~(0x80 | 1 << self.pin) | (up or 0) << self.pin
        s.late = self.line.see(s.late_set, self.ns + CLOCK, self.at)

    def at(self, pin, t):
        return self.cable.level_at(t - self.pads[1]) if pin == 7 else self.own.at(t - self.pads[0])

    def measure(self, r):
        """Lets it speak until the chip has its numbers: [clocks for the swings], [looks at our pin], [looks at the cable]"""
        p = self.lesson.p
        self.write(R.glob(R.G_CTRL), 0x500)
        for _ in range(200):
            self.fresh()
            self.write(R.glob(R.G_PINSEL) + COPY, self.read(R.glob(R.G_PINSEL) + self.pin))
            self.clock(200)
            bits = p.message(r)
            self.say(self.lesson.send(bits))
            self.clock(int((1.6 * p.wave(bits, r)[-1][0] + 12 * p.period + 2500) / CLOCK) + 600)
            if self.read(R.SRAM_BASE + self.names["DONE"]):
                break
        else:
            raise AssertionError("the chip is not done")
        t = [self.read(R.SRAM_BASE + TABLE + i) for i in range(len(SETTINGS) + 128)]
        return t[:len(SETTINGS)], t[len(SETTINGS):][:64], t[len(SETTINGS) + 64:]


def delays(swings, falls=False):
    """What the host makes of the swings: ns of every setting, all from the same unknown moment on.
    A swing of less than two clocks is too fast for an engine, which then sees it slower than it is: f swings a clock look like 1 - f. That begins with the shortest delay,
    so there are only seven ways to read the numbers, and in the right one the delays lie on a line that rises"""
    ways = []
    for fast in range(len(SETTINGS) + 1):
        ns = [CLOCK / 2 / (SWINGS / n if i < len(SETTINGS) - fast else 1 - SWINGS / n) for i, n in enumerate(swings)]
        x, y = statistics.mean(SETTINGS), statistics.mean(ns)
        cell = sum((s - x) * (t - y) for s, t in zip(SETTINGS, ns)) / sum((s - x) ** 2 for s in SETTINGS)
        if cell > 0:
            ways.append((sum((t - y - cell * (s - x)) ** 2 for s, t in zip(SETTINGS, ns)), ns))
    ns = min(ways)[1]
    parts = [ns[0] - t for t in ns[1:]]                     # 1, 2, 4, 8, 16 cells
    parts.append(32 * sum(parts) / 31)
    up, down = CELL["typical"]                              # a falling edge takes a little longer, in every chip by about the same part
    k = (down if falls else up) / (up + down) * 2
    return [k * sum(p for i, p in enumerate(parts) if d >> i & 1) for d in range(64)]


def moment(looks, late):
    """The moment that explains most of the looks, ns: look n was the first one that saw the edge, so it came after look n - 1, each `late` earlier"""
    spans = [((n - 1) * CLOCK - d if n > 1 else -math.inf, n * CLOCK - d) for n, d in zip(looks, late) if n != NONE]
    points = sorted({x for s in spans for x in s})
    points = points[math.isinf(points[0]):]
    best = max(sum(a <= (x + y) / 2 < b for a, b in spans) for x, y in zip(points, points[1:]))
    good = [(x, y) for x, y in zip(points, points[1:]) if sum(a <= (x + y) / 2 < b for a, b in spans) == best]
    return (good[0][0] + good[-1][1]) / 2


def flight(numbers, falls):
    """From our own edge to the moment when the cable's near end crosses the middle, ns"""
    swings, own, far = numbers
    d = delays(swings, falls)
    return moment(far, d) - moment(own, d)


def fitting(seed, i, metres):
    """A made-up protocol whose shortest pulse lasts longer than the way there and back"""
    for n in range(7 * i, 7 * i + 700):
        p = Protocol(seed, 16 * n + 8 + n % 7, (100, 800))
        if p.pulse * 0.95 > 2 * metres * 5 + 40:
            return p


def one(seed, i, metres, k=0.0, zero=None, limit=0.5, pads=(0, 0), p=None):
    p = p or fitting(seed, i, metres)
    r = random.Random(f"{seed}/{i}")
    b = Ruler(Lesson(p), Wire(metres, limits=(limit, limit)), Line(k, f"{seed}/{i}" if zero is None else zero), pads)
    b.allowed = 0xE
    b.teach(Lesson(p).words, p.rest)
    return b.measure(r), p.idle, b


if __name__ == "__main__":
    for i in map(int, sys.argv[1:] or range(6)):
        metres = random.Random(i).uniform(0.5, 30)
        n, idle, b = one("ruler", i, metres, (0, -1, 1)[i % 3])
        print(n[0], f"{metres:.3f} m, {flight(n, idle) / 10:.3f} m", flush=True)
