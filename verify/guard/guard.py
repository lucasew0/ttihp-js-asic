"""The golden model of a chip whose byte-engine has a fence and a watchdog.

  0xB6  [8:0] so many words at the lower end of the memory are shut to its writes, [9] the bit-engines' programs are shut to it, [10] watchdog on, [11] only waking up is a sign of life, not sleeping
        read also: [13] a bit of the two registers has turned over (then there is no fence and no watchdog), [14] it was started again, [15] a write was refused; the host clears both by writing here
  0xB7  [8:0] so many words at the upper end

Only the host moves the fence. What the byte-engine writes to 0xB6 changes nothing: it is a sign of life."""

from dataclasses import dataclass

from lib.sym import pick
from model import chip as C
from model.byte_engine import SLEEP
from model.engine import bit, field_

FENCE, HIGH = 0xB6, 0xB7
BANK, DOG, DOG_SLEEP, UNSOUND, BARKED, REFUSED = (1 << k for k in (9, 10, 11, 13, 14, 15))


@dataclass
class Guard(C.Glue):
    low: int = 0
    high: int = 0
    bank_shut: int = 0
    dog: int = 0
    dog_sleep: int = 0
    lost: int = 0
    barked: int = 0
    refused: int = 0
    even: int = 0           # the parity of each of the two registers
    even_high: int = 0
    asleep = woken = 0                                              # what the byte-engine does in this clock

    def sound(self):
        ones = lambda x, n: sum(bit(x, k) for k in range(n)) & 1
        return (ones(self.low, 9) ^ self.bank_shut ^ self.dog ^ self.dog_sleep ^ self.even ^ 1) & (ones(self.high, 9) ^ self.even_high ^ 1)

    def bus(self, host, byte):
        b = super().bus(host, byte)
        a = b.addr & 511
        outside = pick(b.addr >> 14 == C.SRAM, pick(a < self.low, 1, pick((a ^ 511) < self.high, 1, 0)), 0)
        self.shut = b.valid & b.we & (b.by_host ^ 1) & self.sound() & (outside | (pick(b.addr >> 14 == C.PROGRAMS, 1, 0) & self.bank_shut))
        b.valid = b.valid & (self.shut ^ 1)
        return b

    def read_register(self, b, blocks):
        a = b.addr & 255
        if a == FENCE:
            return self.low | (self.bank_shut << 9) | (self.dog << 10) | (self.dog_sleep << 11) | ((self.sound() ^ 1) << 13) | (self.barked << 14) | (self.refused << 15)
        if a == HIGH:
            return self.high
        return super().read_register(b, blocks)

    def clock(self, ui, uio, b, value, store_word, halted):
        a, wr, v = b.addr & 255, b.writes_register(), b.data
        at = lambda reg: wr & pick(a == reg, 1, 0)
        run, dog = self.byte_run, self.dog & self.sound()
        turn = pick(self.timer == 0xFFFF, 1, 0) | at(C.TIMER)
        alive = (self.asleep & (self.dog_sleep ^ 1)) | self.woken | at(FENCE)
        bark = dog & run & (halted | (turn & self.lost & (alive ^ 1)))
        self.lost = pick(alive | bark | (run ^ 1), 0, self.lost | turn)
        super().clock(ui, uio, b, value, store_word, halted)
        control = at(C.G_CTRL)
        run = (run & ((halted ^ 1) | dog)) | (control & bit(v, 8))
        self.byte_run = pick(control & bit(v, 9) & ((dog ^ 1) | b.by_host), 0, run)
        self.byte_reset = self.byte_reset | bark
        self.barked, self.refused = self.barked | bark, self.refused | self.shut
        mine = at(FENCE) & b.by_host
        if mine:
            self.low, self.bank_shut, self.dog, self.dog_sleep = v & 511, bit(v, 9), bit(v, 10), bit(v, 11)
            self.barked = self.refused = 0
            self.even = sum(bit(v, k) for k in range(12)) & 1
        self.even_high = pick(at(HIGH) & b.by_host, sum(bit(v, k) for k in range(9)) & 1, self.even_high)
        self.high = pick(at(HIGH) & b.by_host, field_(v, 0, 9), self.high)


class GuardChip(C.Chip):
    barks = refusals = 0

    def reset(self):
        super().reset()
        self.glue = Guard(**vars(self.glue))

    def step(self, *a, **k):
        g = self.glue
        events = (sum(int(f.level > 0) << i for i, f in enumerate(self.rx)) | (int(any(f.level < 4 for f in self.tx)) << 4) | (int(self.to_byte.level > 0) << 5)
                  | (int(any(e.s.irq for e in self.engines)) << 6) | (int(g.timer == 0xFFFF) << 7))
        g.asleep = int(self.byte.phase == SLEEP)
        g.woken = int(g.asleep and events & self.byte.ir & 255 != 0)
        before = g.barked
        super().step(*a, **k)
        self.barks += g.barked > before
        self.refusals += g.shut
