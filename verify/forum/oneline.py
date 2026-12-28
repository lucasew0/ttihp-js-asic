"""One wire with a pull-up: the chip on two engines, and at the other end the stranger's device, which plays its recordings."""

import bisect
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, ".."), os.path.join(HERE, "../heldout")) if p not in sys.path]

import odd_programs as F  # noqa: E402
from heldout.bench import CLOCK_NS, UIO, Bench, R, basm  # noqa: E402

CHIP = 15                                               # beside the pins: what the chip alone does to the wire
ANSWERS, OUT = 384, 448


class Wire(Bench):
    """`skew`: how much slower the device's clock is, `jitter`: how far each of its edges may be off, both as parts of a bit."""

    def __init__(self, seed, skew=0.015, jitter=0.03, rest=1):
        self.low, self.plan, self.rest = not rest, [], rest     # the device's level, and what it will do: [(clock, level)]
        super().__init__(seed)
        self.skew, self.jitter = 1 + self.rng.uniform(-skew, skew), jitter

    def levels(self):
        v, driven = super().levels(), self.sim.uio_oe & 1
        chip = v & 1 if driven else self.rest                   # what the wire would do without the device
        wire = chip & (not self.low) if self.rest else chip | (not self.low)
        return v & ~1 | wire | chip << CHIP

    def clock(self, n=1):
        end = self.n + n
        while self.plan and self.plan[0][0] < end:
            t, level = self.plan.pop(0)
            super().clock(max(0, t - self.n))
            self.low = not level
            v = self.levels()
            self.pins.append((self.n, v))
            self.sim.uio_in = v & 0xFF
        super().clock(end - self.n)

    def edges(self, spans, at=None, unit=1.0):
        """The device drives (level, length in clocks) one after the other, from `at` on. Returns the clock of the end."""
        t = self.n + 10 if at is None else at
        for level, length in spans:
            self.plan.append((round(t + self.rng.uniform(-1, 1) * self.jitter * unit), level))
            t += length * self.skew
        self.plan.append((round(t), self.rest))
        return round(t)

    def say(self, data, bit, at=None, parity=False, pause=0.0):
        spans = []
        for byte in data:
            bits = [0] + [byte >> i & 1 for i in range(8)] + [bin(byte).count("1") & 1] * parity + [1]
            spans += [(v, bit) for v in bits]
            spans[-1] = (1, bit * (1 + pause * self.rng.random()))
        return self.edges(spans, at, bit)

    def serial_bytes(self, bit, pin=CHIP, parity=False):
        """An independent reader of serial bytes since the last `record`: [(clock of the start, byte)]."""
        out, free, n = [], 0, 11 if parity else 10
        times, levels = [t for t, _ in self.pins], [v >> pin & 1 for _, v in self.pins]
        for k in range(1, len(times)):
            if levels[k - 1] and not levels[k] and free <= times[k] < self.n - (n - 0.4) * bit:         # a whole byte
                bits = [levels[bisect.bisect(times, times[k] + bit * (i + 0.5)) - 1] for i in range(n)]
                assert bits[0] == 0 and bits[-1] == 1 and (not parity or sum(bits[1:-1]) % 2 == 0), f"no byte: {bits}"
                out.append((times[k], sum(b << i for i, b in enumerate(bits[1:9]))))
                free = times[k] + (n - 0.6) * bit
        return out

    # ------------------------------------------------------------ the chip's side
    def serial(self, bit, parity=False, t=4):
        """Engine 0 sends serial bytes and engine 1 hears them. `bit` in clocks."""
        n, tick = 9 if parity else 8, bit * CLOCK_NS / t
        self.engine(0, F.TALK.format(w=t - 2, last=n - 1), tick, out={0: UIO}, od=(0,), bits=n, lsb=True, autopull=False)
        self.engine(1, F.HEAR.format(w=t - 2, last=n - 1, half=f"[{t // 2 - 1}]", wait=f"[{t - 3}]"), tick, read={0: UIO}, rx_bits=n + 1, lsb=True,
                    autopush=True)

    def load(self, program, bit, me=0, after10=0, crc=(0, 0), words=(), **k):
        """The byte program; `crc`: settings of the first CRC unit; `words`: [(place in memory, words)]."""
        silence = round(20 * bit)
        turns, first = silence // 65536 + 1, 65535 - silence % 65536
        self.code, _ = basm(program.format(lost="frame" if "frame:" in program else "idle", me=me, first=first, turns=turns, after10=after10,
                                           bit=65535 - min(round(bit), 65000), **k))
        assert len(self.code) <= 384, len(self.code)
        self.write(R.SRAM_BASE, self.code)
        for place, w in words:
            self.write(R.SRAM_BASE + place, list(w))
        self.write(R.glob(R.CRC0), [crc[0], crc[1]])

    def mail(self):
        out = []
        while self.read(R.glob(R.MBOX_STAT)) & 0x80:
            out.append(self.read(R.glob(R.MBOX)))
        return out
