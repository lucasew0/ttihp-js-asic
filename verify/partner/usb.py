"""A USB host for the chip's device program that behaves like real ones: resets, long requests, lost and broken packets."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")]

import test_cores as cores  # noqa: E402
import test_usb_ls as fw  # noqa: E402
from lib.board import R, run  # noqa: E402
from protocols import usb_ls as usb  # noqa: E402

BIT = usb.BIT_NS


class Host:
    """The bus, the host and everything that both sides sent. `ppm` and `jitter_ns` make the host's clock worse."""

    def __init__(self, requests=None, **wave):
        self.b, self.wave, self.seed, self.address, self.turnaround = cores.bench_chip(), wave, 0, 0, []
        self.mine, self.line, self.clash = None, [(0.0, usb.J)], 0
        self.b.ui = 1
        self.b.every_clock.append(self._line)

        class Bus:
            def __init__(self, *_):
                pass
        stubs = dict(UsbBus=Bus) | (dict(MOUSE=requests) if requests else {})
        with cores.borrowed(fw, self.b, **stubs) as dut:
            run(fw.start_device(dut))
        self.wait(20)

    def _line(self, s):
        chip = (s.uo_out >> 1 & 1, s.uo_out & 1) if s.uo_out >> 2 & 1 else None
        self.clash += chip is not None and self.mine is not None
        level = self.mine or chip or usb.J
        if level != self.line[-1][1]:
            self.line.append((self.b.ns, level))
        self.b.ui = level[0] << 1 | level[1]

    def wait(self, bits):
        self.b.clock(round(bits * BIT * 60 / 1000))

    def _play(self, wave):
        for t, v in wave:
            while self.b.ns < t:
                self.b.clock()
            self.mine = v
        self.b.clock(40)
        self.mine = None

    def send(self, packet, gap=3):
        """Returns when the packet ended: SE0 to J."""
        self.seed += 1
        wave = usb.waveform(packet, start_ns=self.b.ns + gap * BIT, seed=self.seed, **self.wave)
        self._play(wave)
        return wave[-1][0]

    def idle_pulse(self):
        """What a low-speed device sees every millisecond instead of a start of frame."""
        t = self.b.ns + 3 * BIT
        self._play([(t, usb.SE0), (t + 2 * BIT, usb.J)])
        self.wait(8)

    def reset(self, us=10_000 / 100):
        """At least 10 ms in the specification; here 100 us, forty times what a device may take for a reset."""
        t = self.b.ns + 3 * BIT
        self._play([(t, usb.SE0), (t + us * 1000, usb.J)])
        self.address = 0
        self.wait(20)

    def answer(self, end, bits=20):
        """The packet that begins within `bits` of `end`, or None."""
        while self.b.ns < end + bits * BIT:
            self.b.clock(20)
            if any(t > end + BIT / 2 and v == usb.K for t, v in self.line[-3:]):
                break
        else:
            return None
        for _ in range(400):
            wave = [e for e in self.line if e[0] > end + BIT / 2]
            if len(wave) > 1 and wave[-1][1] == usb.J and wave[-2][1] == usb.SE0:
                break
            self.wait(1)
        self.wait(2)
        r = usb.decode([(end, usb.J)] + wave)[0]
        assert r.errors == [], r
        turn = (r.start_ns - end) / BIT
        assert usb.TURNAROUND_BITS[0] <= turn <= usb.TURNAROUND_BITS[1], f"answer after {turn:.2f} bits"
        self.turnaround.append(turn)
        return r

    def out(self, kind, toggle, payload, endpoint=0):
        self.send(usb.token(kind, self.address, endpoint))
        r = self.answer(self.send(usb.data(toggle, payload)))
        return r and r.name

    def in_(self, ack=True, endpoint=0):
        r = self.answer(self.send(usb.token("IN", self.address, endpoint)))
        if r and r.name in usb.DATAS and ack:
            self.send(usb.handshake("ACK"))
        return r

    def read(self, setup, stop=None):
        """A control transfer that reads. None after a STALL. `stop`: end it after so many packets."""
        assert self.out("SETUP", "DATA0", setup) == "ACK"
        want, got, toggle, n = setup[6] | setup[7] << 8, b"", 1, 0
        while len(got) < want and n != stop:
            r = self.in_()
            assert r, "no answer"
            if r.name == "STALL":
                return None
            assert r.name == f"DATA{toggle}", r
            got, toggle, n = got + r.payload, toggle ^ 1, n + 1
            if len(r.payload) < 8:
                break
        assert self.out("OUT", "DATA1", b"") == "ACK"
        return got

    def write(self, setup):
        assert self.out("SETUP", "DATA0", setup) == "ACK"
        r = self.in_()
        if r.name == "STALL":
            return None
        assert (r.name, r.payload) == ("DATA1", b""), r
        return True


def request(kind, number, value=0, index=0, length=0):
    return bytes([kind, number]) + b"".join(v.to_bytes(2, "little") for v in (value, index, length))


def descriptor(what, length, index=0):
    return request(0x80, 6, what << 8 | index, 0, length)


def set_address(a):
    return request(0, 5, a)
