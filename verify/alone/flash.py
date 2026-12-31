"""A 25-series SPI flash as strict as its data sheet, as far as the chip uses it, and a chip that has one on its pins.

The flash answers only command 0x03 with a 24-bit address, changes its output `late` clocks after SCK fell, wants CS_n high for 50 ns
between commands, and complains when SCK is too fast, when WP or HOLD are low, when another memory on the same wires is
selected, or when the chip drives the wire on which the flash speaks."""

from collections import deque

from design import CHIP, TOP
from image import STEP
from lib.board import CLOCK_NS, CSN, SCK, Board

CS, DI, DO, CK = 1, 2, 4, 8


class Flash:
    def __init__(self, data, late=0, idle=1, asleep=0):
        """`late`: more clocks until the chip can see an answer. `idle`: level of the wire while the flash is silent. `asleep`: clocks after which it listens"""
        self.data, self.idle, self.asleep = data, idle, asleep
        self.out = deque([idle] * (late + 1), late + 1)
        self.cs, self.ck, self.high, self.low, self.n = 1, 0, 1000, 0, 0
        self.bits, self.reads, self.wrong, self.level = None, [], [], idle

    def clock(self, uio_out, uio_oe):
        """After a clock: what the chip drives. Returns what it will see on uio2 at its next clock"""
        self.n += 1
        cs = uio_out & CS if uio_oe & CS else 1             # a resistor on the board pulls CS_n up
        ck = bool(uio_out & CK) if uio_oe & CK else self.ck
        if not cs:
            if uio_oe & DO:
                self.wrong.append((self.n, "both drive the flash's data wire"))
            if uio_oe & 0xF0 != 0xF0 or uio_out & 0xF0 != 0xF0:
                self.wrong.append((self.n, "WP, HOLD or another memory"))
        if cs:
            self.high += 1
            self.bits, self.level = None, self.idle
        elif self.cs:
            if self.high * CLOCK_NS < 50:
                self.wrong.append((self.n, "CS_n high too short"))
            if ck:
                self.wrong.append((self.n, "CS_n fell with SCK high"))
            self.bits, self.high = [], 0
            if self.n < self.asleep:
                self.bits = None
        elif self.bits is not None:
            if ck and not self.ck:
                if self.n - self.low < 2:                    # 50 MHz at the most for this command
                    self.wrong.append((self.n, "SCK too fast"))
                if len(self.bits) < 32:
                    self.bits.append(bool(uio_out & DI))
                    if len(self.bits) == 32:
                        v = int("".join(str(int(b)) for b in self.bits), 2)
                        if v >> 24 != 3:
                            self.wrong.append((self.n, f"command {v >> 24:#x}"))
                        self.at = (v & 0xFFFFFF) * 8
                        self.reads.append(v & 0xFFFFFF)
            if self.ck and not ck:
                self.low = self.n
                if len(self.bits) == 32:
                    byte = self.data(self.at // 8) if callable(self.data) else self.data[self.at // 8] if self.at // 8 < len(self.data) else 0xFF
                    self.level = byte >> (7 - self.at % 8) & 1
                    self.at += 1
        self.cs, self.ck = cs, ck
        self.out.append(self.level)
        return self.out[0]


def flash_of(images):
    """{number: image} -> what the flash holds"""
    out = bytearray(b"\xFF" * (max(images) * STEP + len(images[max(images)])))
    for n in sorted(images):
        assert all(m <= n or m * STEP >= n * STEP + len(images[n]) for m in images), f"image {n} reaches into the next one"
        out[n * STEP:n * STEP + len(images[n])] = images[n]
    return bytes(out)


class Alone(Board):
    """A chip with a flash and no computer: only two wires of the host's port are tied, and the switches say which image"""

    def __init__(self, flash, pick=0, strap=SCK, **inputs):
        self.flash, self.pick, self.strap = flash, pick, strap
        super().__init__(CHIP, TOP, **{"uio_in": 0xFF, "ena": 1, **inputs})

    def clock(self, n=1):
        if self.n == 0:                                     # Board's own reset
            self.spi, self.ui = self.strap, self.pick
        for _ in range(n):
            s = self.sim
            s.uio_in = s.uio_in & ~DO | DO * self.seen if hasattr(self, "seen") and not self.flash.cs else s.uio_in
            super().clock()
            self.seen = self.flash.clock(s.uio_out, s.uio_oe)

    @property
    def busy(self):
        return self.sim.uio_oe == 0xFB and not self.flash.cs

    def boot(self, limit=2_000_000):
        """Clocks until the image was read and the pins are free"""
        n = self.n
        self.until(lambda s: self.flash.reads and self.flash.cs and s.uio_oe != 0xFB, limit, "the chip")
        return self.n - n


__all__ = ["CSN", "SCK", "Alone", "Flash", "flash_of"]
