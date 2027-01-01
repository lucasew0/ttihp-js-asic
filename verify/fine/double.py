"""python fine/double.py FIRST LAST: 60 Mbit/s into memory, one bit on every clock, from a device that nobody has tuned.

The chip gives a clock of 30 MHz, the device puts a bit on its wire at every edge, as memories with a double data rate do. What comes back is late by 4 to 50 ns, by cable and
device, and for 4 to 9 of the 16.7 ns the wire is still changing. Whoever looks once a clock may look just then, every time, and has no choice.
So the host lets the device send words that it knows, tries the 64 settings, and stays in the middle of those that are right. Memory controllers and FPGAs do that (read levelling)."""

import random
import sys

import conftest  # noqa: F401
from line import Line
from design import CHIP, TOP
from lib.board import Board, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm

CLOCK, DATA, CK = 1e3 / 60, 7, 1
LISTEN = """
   wait rise l0
.wrap_target
   in l0
.wrap
"""
TICK = """
   out l0 1
   out l0 0
"""
MOST = 300                              # words, in the upper part of the memory
# ten words in 160 clocks, just as fast as they come
STORE = """
        ldi  r3, LOW
        lui  r3, HIGH
        ldi  r5, TENS
        waitev 1
""" + 5 * "        nop                             ; let one or two more words come\n" + "more:\n" + "".join(f"        in   r1, RX\n        st   r1, [r3+{i}]\n" for i in range(10)) + """
        addi r3, r3, 10
        nop
        addi r5, r5, -1
        bne  more
        halt
"""


class Device:
    """Sends a 1 and then its bits, one at every edge of the clock, and nothing (0) after them"""

    def __init__(self, late, blur, seed):
        self.late, self.blur, self.bits, self.first, self.r = late, blur, [], None, random.Random(f"{seed}/device")

    def at(self, t):
        if self.first is None or not self.bits:
            return 0
        x = (t - self.late - self.first) / CLOCK
        k = int(x // 1)
        now, was = (self.bits[i] if 0 <= i < len(self.bits) else 0 for i in (k, k - 1))
        return now if (x - k) * CLOCK >= self.blur or now == was else self.r.getrandbits(1)


class Fast(Board):
    def __init__(self, device, line):
        self.device, self.line, self.was, self.edge = device, line, 0, 0
        super().__init__(CHIP, TOP, ena=1)
        self.every_clock.append(self.wires)
        self.setup_engine(0, assemble(LISTEN), div=1, shift=R.shift_cfg(tx_bits=0, rx_bits=16, tx_lsb=True, rx_lsb=True, autopull=False, autopush=True), lanein0=R.lane_in(R.LATE_PIN))
        self.setup_engine(1, assemble(TICK), div=1, lanecfg=R.lane_cfg({0: {"oe"}}))
        self.write(R.glob(R.G_PINSEL) + CK, [R.pinsel(1, 0)])

    def wires(self, s):
        now = s.uio_out >> CK & 1 if s.uio_oe >> CK & 1 else 0
        if now != self.was:
            self.was, self.edge = now, self.ns + 5
            if self.device.first is None:
                self.device.first = self.edge
        s.uio_in = self.device.at(self.ns + CLOCK) << DATA
        s.late = self.line.see(s.late_set, self.ns + CLOCK, lambda pin, t: self.device.at(t))

    def frame(self, words, steps):
        """What arrives in the chip's memory of these words, taken `steps` cells later"""
        n = len(words)
        assert n % 10 == 0 and n <= MOST
        code, _ = basm(STORE, origin=0, consts=dict(RX=R.eng(0, R.E_RXFIFO) & 0xFF, LOW=512 - n & 0xFF, HIGH=512 - n >> 8, TENS=n // 10))
        self.write(R.glob(R.G_CTRL), [0x2F0])
        self.write(R.glob(R.LATE), [R.late(DATA, steps)])
        for _ in range(5):
            self.read(R.eng(0, R.E_RXFIFO))
        self.write(R.SRAM_BASE, code)
        self.device.first, self.device.bits = None, [1] + [w >> i & 1 for w in words for i in range(16)]
        self.write(R.glob(R.G_CTRL), [0x501])           # the byte-engine and the listener, and then the clock
        self.clock(20)
        self.write(R.glob(R.G_CTRL), [2])
        self.clock(16 * n + 200)
        self.write(R.glob(R.G_CTRL), [0x2F0])
        return [self.read(R.SRAM_BASE + 512 - n + i) for i in range(n)]


def train(b, r):
    """The middle of the longest row of settings that are right twice"""
    words = [r.getrandbits(16) for _ in range(10)]
    good = [all(b.frame(words, s) == words for _ in range(2)) for s in range(64)]
    best, n = (0, 0), 0
    for s, ok in enumerate(good + [False]):
        if ok:
            n += 1
        else:
            best, n = max(best, (n, s)), 0
    return best[1] - (best[0] + 1) // 2, best[0], good


def one(i):
    r = random.Random(f"double/{i}")
    late, blur, k = r.uniform(4, 50), r.uniform(4, 9), r.uniform(-1, 1)
    b = Fast(Device(late, blur, i), Line(k, i))
    steps, width, good = train(b, r)
    words = [[r.getrandbits(16) for _ in range(MOST)] for _ in range(3)]
    tuned = sum(b.frame(w, steps) == w for w in words)
    plain = sum(b.frame(w, 0) == w for w in words)
    return late, blur, k, steps, width, tuned, plain


if __name__ == "__main__":
    a, z = map(int, sys.argv[1:])
    t = p = 0
    for i in range(a, z):
        late, blur, k, steps, width, tuned, plain = one(i)
        t, p = t + tuned, p + plain
        print(f"{i}: {late:.1f} ns late, changing for {blur:.1f}, corner {k:+.1f}: {width} good settings, {tuned} of 3 frames of {MOST} words right with the middle one, {plain} without delay", flush=True)
    print(t, p, 3 * (z - a))
