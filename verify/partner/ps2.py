"""A PS/2 computer for the chip's keyboard program that behaves like real ones: it stops the clock, gives up, sends damaged bytes and
asks for repeats. Every edge that the keyboard makes is checked against the timing rules."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")]

import test_cores as cores  # noqa: E402
import test_ps2 as fw  # noqa: E402
from lib.board import R  # noqa: E402
from protocols import ps2  # noqa: E402

REST_US = 50                            # the clock is free for this long before the keyboard may start


class Host:
    def __init__(self):
        self.b = b = cores.bench_chip()
        self.clk = self.data = 1        # what the host lets go (1) or pulls low (0)
        self.wires, self.chip = (1, 1), (1, 1)
        self.fall = self.rise = self.moved = self.stop = -1e9
        self.bits, self.got, self.errors, self.sending = [], [], [], False
        b.every_clock.append(self._watch)
        b.setup_engine(0, fw.assemble(fw.DEVICE_BITS), div=fw.DEVICE_DIV,
                       shift=R.shift_cfg(tx_bits=11, rx_bits=16, autopull=False, autopush=False),
                       lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(R.uio(fw.CLK), R.uio(fw.DATA)))
        for pin in (fw.CLK, fw.DATA):
            b.write(R.glob(R.G_PINSEL) + R.uio(pin), R.pinsel(0, pin))
        b.write(R.SRAM_BASE, fw.keyboard_image())
        b.write(R.glob(R.G_CTRL), 0x101)

    def wrong(self, text):
        self.errors.append(f"{self.b.ns / 1000:.0f} us: {text}")

    def _watch(self, s):
        low = s.uio_oe & ~s.uio_out
        chip = (1 - (low >> fw.CLK & 1), 1 - (low >> fw.DATA & 1))
        wires = (chip[0] & self.clk, chip[1] & self.data)
        s.uio_in = 0xFF & ~(1 << fw.CLK | 1 << fw.DATA) | wires[0] << fw.CLK | wires[1] << fw.DATA
        now = self.b.ns / 1000
        if chip != self.chip and not self.sending and not self.bits and 0 in chip and self.chip == (1, 1):
            if now - self.rise < REST_US or not self.clk and now - self.stop > 25:
                self.wrong(f"the keyboard starts {now - self.rise:.0f} us after the clock was free")
        self.chip = chip
        if wires == self.wires:
            return
        was, self.wires = self.wires, wires
        if wires[1] != was[1]:
            self.moved = now
            if not self.sending and self.bits and not wires[0] and self.clk:
                self.wrong("data moves while the clock is low")
        if wires[0] and not was[0]:
            if self.clk and self.bits and self.stop < self.fall and not 29.9 <= now - self.fall <= 50:
                self.wrong(f"clock low for {now - self.fall:.0f} us")
            self.rise = now
        if was[0] and not wires[0]:
            self.fall, since = now, now - self.rise
            if not self.clk:
                return
            if self.bits and not 29.9 <= since <= 50:
                self.wrong(f"clock high for {since:.0f} us")
            if not self.sending and now - self.moved < 5:
                self.wrong("data moves less than 5 us before the clock falls")
            self.bits.append(wires[1])
            if not self.sending and len(self.bits) == 11:
                byte, other, errors = ps2.unpack(self.bits)
                for e in errors + ["no stop bit"] * other:
                    self.wrong(e)
                self.got.append(byte)
                self.bits = []

    def wait(self, us):
        self.b.clock(round(us * 60))

    def until(self, condition, us, what):
        self.b.until(lambda _: condition(), round(us * 60), what)

    def hold(self, us=120):
        """Stop the clock. What the keyboard was sending does not count, unless its last clock had begun."""
        self.clk, self.stop = 0, self.b.ns / 1000
        self.wait(us)
        assert self.chip == (1, 1), "the keyboard does not let go of the lines"
        self.bits = []

    def free(self):
        self.clk = self.data = 1

    def key(self, code):
        """Our own side has a key for the computer."""
        self.b.until(lambda _: self.b.read(R.glob(R.MBOX_STAT)) & 1 == 0, 3_000_000, "room in the mailbox")
        self.b.write(R.glob(R.MBOX), code)

    def bytes(self, *want, ms=3, rest_us=400):
        """The keyboard sends these bytes, and then nothing for a while."""
        for _ in range(int(ms * 1000 / 20) * max(1, len(want))):
            if len(self.got) >= len(want):
                break
            self.wait(20)
        self.wait(rest_us)
        got, self.got = self.got, []
        assert got == list(want), f"{[hex(v) for v in got]}, not {[hex(v) for v in want]}"
        assert not self.errors, self.errors[:4]

    def send(self, byte, parity=0, stop=1, give_up=None, hold_us=120, slow_us=3):
        """Returns True if the keyboard acknowledged. `give_up`: stop the clock again after so many clocks."""
        self.hold(hold_us)
        self.data = 0
        self.wait(5)
        self.sending, self.bits = True, []
        self.clk = 1
        bits = ps2.frame(byte)[1:]
        bits[8] ^= parity
        bits[9] = stop
        for i, bit in enumerate(bits):
            self.until(lambda: len(self.bits) > i, 15_000, "a clock from the keyboard")
            if give_up == i:
                self.wait(slow_us)
                self.sending = False
                self.data = 1
                self.hold()
                self.free()
                return None
            self.wait(slow_us)
            self.data = bit
        self.until(lambda: len(self.bits) > 10, 200, "the last clock")
        ack = self.wires[1] == 0
        self.until(lambda: self.wires == (1, 1) or not self.data and self.wires[0], 100, "the end of the acknowledge")
        self.data = 1
        self.sending, self.bits = False, []
        return ack

    def command(self, byte, *answers, **how):
        assert self.send(byte, **how), f"{byte:#x} not acknowledged"
        self.bytes(*answers)
