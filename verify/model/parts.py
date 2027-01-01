"""Golden models of the mid-plane: FIFO and CRC unit, one call per clock."""

from dataclasses import dataclass

from lib.sym import pick
from model.engine import bit, field_

DEPTH = 4
MASK32 = 0xFFFFFFFF


class Fifo:
    def __init__(self, words=()):
        self.words = list(words)
        self.slots, self.wp = [0] * DEPTH, 0        # only for what an empty FIFO still shows

    @property
    def level(self):
        return len(self.words)

    @property
    def head(self):
        """The oldest word. An empty FIFO shows an old one: do not rely on it."""
        return self.words[0] if self.words else self.slots[self.wp]

    def step(self, push, data, pop, clear=0):
        """A push into a full FIFO and a pop from an empty one do nothing. `clear` empties it, a word pushed on that clock included."""
        push = push and self.level < DEPTH
        if pop and self.words:
            self.words.pop(0)
        if push:
            self.words.append(data)
            self.slots[self.wp] = data
            self.wp = (self.wp + 1) % DEPTH
        if clear:
            self.words, self.wp = [], 0


def crc_bit(crc, b, width, poly, reflected):
    """One bit into a CRC register of `width` bits, as in every CRC tutorial."""
    mask = ((1 << width) - 1) & MASK32
    feedback = pick(reflected, crc & 1, (crc >> ((width - 1) & 31)) & 1) ^ b
    shifted = pick(reflected, crc >> 1, (crc << 1) & MASK32)
    return (shifted ^ pick(feedback, poly, 0)) & mask


@dataclass
class Crc:
    cfg: int = 0
    poly: int = 0
    init: int = 0
    crc: int = 0
    tap_v: int = 0
    tap_bit: int = 0
    tap_init: int = 0
    tap_sum: int = 0        # the tap says: the first bit of the checksum has been used
    feed: int = 0           # byte being fed, and bits left
    feed_left: int = 0
    left: int = 0           # places still to be searched
    match: int = 0          # a clock ago the sum was what the high half of init says; lanes can listen to it
    can_search: int = 0     # patch 33
    settings = 0x1FFF       # no annotation: the same for all; 0x7FF on a chip whose engines do not know the checksum

    @property
    def searching(self):
        return pick(self.can_search & bit(self.cfg, 11) & (self.left != 0) & (self.crc != self.init), 1, 0) if self.can_search else 0

    def first(self):
        """The bit of the checksum that goes over the wire next"""
        width = field_(self.cfg, 0, 5) + 1
        return pick(bit(self.cfg, 5), self.crc & 1, (self.crc >> ((width - 1) & 31)) & 1)

    def sums(self):
        """What the engines see of it: 4-bit masks for sending and receiving. CFG bit 12 turns it over."""
        c = self.cfg
        mine = (bit(c, 6) & (self.first() ^ bit(c, 12))) << field_(c, 7, 2)
        return pick(bit(c, 9), 0, mine), pick(bit(c, 9), mine, 0)

    def step(self, tx, rx, init_tx, init_rx, we=0, addr=0, data=0, sum_tx=0, sum_rx=0):
        """tx, rx: (valid, bit) of each engine as 4-bit masks; init_*, sum_*: 4-bit masks."""
        c = self.cfg
        width, reflected = field_(c, 0, 5) + 1, bit(c, 5)
        self.match = (bit(c, 4) ^ 1) & pick((self.crc & 0xFFFF) == (self.init >> 16), 1, 0)
        tap = pick(self.tap_v, 1, 0)
        feeding = pick(self.feed_left != 0, 1, 0) & (tap ^ 1)
        lsb_first = bit(c, 10)
        search = self.searching
        self.left = pick(search, (self.left - 1) & 0x3FFF, self.left) if self.can_search else 0
        b = pick(tap, pick(self.tap_sum, self.first(), self.tap_bit), pick(search, 0, pick(lsb_first, self.feed & 1, field_(self.feed, 7, 1))))
        after = crc_bit(self.crc, b, width, self.poly, reflected)
        self.crc = pick(self.tap_init, self.init & (((1 << width) - 1) & MASK32), pick(tap | feeding | search, after, self.crc))
        self.feed = pick(feeding, pick(lsb_first, self.feed >> 1, (self.feed << 1) & 255), self.feed)
        self.feed_left = pick(feeding, (self.feed_left - 1) & 15, self.feed_left)
        # the tap reaches the register one clock later
        eng, on, from_rx = field_(c, 7, 2), bit(c, 6), bit(c, 9)
        self.tap_v = on & bit(pick(from_rx, rx[0] | sum_rx, tx[0] | sum_tx), eng)
        self.tap_sum = bit(pick(from_rx, sum_rx, sum_tx), eng)
        self.tap_bit = bit(pick(from_rx, rx[1], tx[1]), eng)
        self.tap_init = on & bit(pick(from_rx, init_rx, init_tx), eng)
        if we:
            low = lambda v: (v & 0xFFFF0000) | data
            high = lambda v: (v & 0xFFFF) | (data << 16)
            if addr == 0:
                self.cfg = data & (0x1FFF if self.can_search else 0x17FF) & self.settings
            elif addr == 1:
                self.poly = low(self.poly)
            elif addr == 2:
                self.poly = high(self.poly)
            elif addr == 3:
                self.init = low(self.init)
            elif addr == 4:
                self.init = high(self.init)
            elif addr == 5:
                self.crc = low(self.crc)
                self.left = 0
            elif addr == 6:
                self.crc = high(self.crc)
            elif self.can_search and bit(c, 11):
                self.left = data & 0x3FFF
            else:
                self.feed, self.feed_left = data & 255, 8

    def read(self, addr):
        if addr == 0:
            return self.cfg | (pick(self.feed_left != 0, 1, 0) << 15)
        for i, v in ((1, self.poly), (3, self.init), (5, self.crc)):
            if addr == i:
                return v & 0xFFFF
            if addr == i + 1:
                return v >> 16
        if self.can_search:
            return pick(bit(self.cfg, 11), self.left | (self.searching << 15), 0)
        return 0
