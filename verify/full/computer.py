"""A computer with a port for full speed, and something on the other side of the adapter's serial line.

The computer is that of partner/usb.py with the numbers of full speed: it checks every packet, bit times, checksums, and how soon an answer comes."""

import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, x) for x in ("../typist", "../partner", "..", "../fuzz", "../cores")]

import full  # noqa: E402
from fullspeed import BIT, usb  # noqa: E402
from lib.board import CLOCK_NS, run  # noqa: E402
from partner_board import Bench  # noqa: E402

_spec = importlib.util.spec_from_file_location("partner_fs", os.path.join(HERE, "../partner/usb.py"))
partner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(partner)
partner.usb, partner.BIT = usb, BIT
request, descriptor = partner.request, partner.descriptor


NOISE = "sof", "other", "token", "data", "pid", "again", "no ack", "endpoint 2", "endpoint 3", "sync"


class Computer(partner.Host):
    """`gap`: bit times between an answer and the computer's next packet, 2 is the least. `clock` of the bench: like every chip's, 60 MHz"""

    def __init__(self, gap=2, baud=115_200, late=full.LATE, half=5, setup=full.setup, **wave):
        self.b, self.wave, self.seed, self.address, self.turnaround = Bench(half), wave, 0, 0, []
        self.broken = 0
        self.mine, self.line, self.clash, self.gap, self.baud = None, [(0.0, usb.J)], 0, gap, baud
        self.b.look = self._line
        self.b.ui = 2
        self.b.device = 1 << full.SER_IN
        self.serial, self.out_toggle, self.in_toggle, self.sofs, self.naks = [(0.0, 1)], 0, 0, 0, 0
        run(setup(self.b.host, baud, late))
        self.serial = [(self.b.ns, 1)]                          # before that, no output of this chip is high
        self.wait(20)

    def _line(self, s):
        chip = (s.uo_out >> 1 & 1, s.uo_out & 1) if s.uo_out >> 2 & 1 else None
        self.clash += chip is not None and self.mine is not None
        level = self.mine or chip or usb.J
        if level != self.line[-1][1]:
            self.line.append((self.b.ns, level))
        self.b.ui = level[0] << 1 | level[1]
        if (s.uo_out >> full.SER_OUT & 1) != self.serial[-1][1]:
            self.serial.append((self.b.ns, s.uo_out >> full.SER_OUT & 1))

    def _play(self, wave):
        for t, v in wave:
            self.b.clock(max(0, math.ceil((t - self.b.ns) / CLOCK_NS - 1e-6)))
            self.mine = v
            self._line(self.b.sim)
        self.b.clock(5)                                         # J for one bit, then hands off
        self.mine = None
        self._line(self.b.sim)

    def send(self, packet, gap=None):
        del self.line[:-4]
        return super().send(packet, self.gap if gap is None else gap)

    def sof(self):
        """What a full-speed device sees every millisecond"""
        self.sofs += 1
        v = self.sofs & 0x7FF
        v |= usb.crc5(v) << 11
        self.send(bytes([usb.pid_byte("SOF"), v & 0xFF, v >> 8]))

    def reset(self, us=100):
        t = self.b.ns + 3 * BIT
        self._play([(t, usb.SE0), (t + us * 1000, usb.J)])
        self.address = self.out_toggle = self.in_toggle = 0
        self.wait(20)

    def in_(self, ack=True, endpoint=0):
        """At endpoint 0 a computer asks again as long as it hears NAK"""
        for _ in range(200):
            r = super().in_(ack, endpoint)
            if endpoint or r is None or r.name != "NAK":
                break
            self.naks += 1
        return r

    def answer(self, end, bits=18):
        """The packet that begins within `bits` of `end`, or None. One that breaks off before the end of its PID, or has a damaged one, is no answer"""
        def since():
            return [e for e in self.line if e[0] > end + BIT / 2]
        while not since():
            if self.b.ns > end + bits * BIT:
                return None
            self.b.clock(1)
        for _ in range(4000):
            wave = since()
            if len(wave) > 1 and wave[-1][1] == usb.J and wave[-2][1] == usb.SE0:
                break
            self.b.clock(1)
        r = usb.decode([(end, usb.J)] + wave)[0]
        turn = (r.start_ns - end) / BIT
        assert usb.TURNAROUND_BITS[0] <= turn <= usb.TURNAROUND_BITS[1], f"answer after {turn:.2f} bits"
        self.turnaround.append(turn)
        if not r.raw or r.raw == b"\x01":                       # SYNC and less than a PID, or one whose two halves don't fit: a computer throws it away (USB 2.0, 8.3.1)
            self.broken += 1
            return None
        assert r.errors == [], r
        return r

    # ---- the serial port, as a driver uses it
    def write_text(self, data):
        """One packet to endpoint 1. False if the adapter has no room yet"""
        r = self.out("OUT", f"DATA{self.out_toggle}", data, endpoint=1)
        assert r in ("ACK", "NAK"), r
        self.out_toggle ^= r == "ACK"
        return r == "ACK"

    def read_text(self, ack=True):
        r = self.in_(ack, endpoint=1)
        assert r, "no answer"
        if r.name == "NAK":
            return b""
        assert len(r.payload) < 8, "a full packet: a driver would wait for more"
        fresh = r.name == f"DATA{self.in_toggle}"
        self.in_toggle ^= fresh and ack
        return r.payload if fresh and ack else b""

    def heard(self):
        """What the adapter said on its serial line"""
        out, one, k, wave = bytearray(), 1e9 / self.baud, 0, self.serial + [(self.b.ns, 1)]

        def at(t):
            nonlocal k
            while k + 1 < len(wave) and wave[k + 1][0] <= t:
                k += 1
            return wave[k][1]
        n = 1
        while n < len(wave) - 1:
            if wave[n][1]:
                n += 1
                continue
            t = wave[n][0]
            bits = [at(t + (i + 0.5) * one) for i in range(10)]
            assert bits[0] == 0 and bits[9] == 1, f"a damaged character at {t:.0f} ns"
            out.append(sum(b << i for i, b in enumerate(bits[1:9])))
            while n < len(wave) and wave[n][0] < t + 9.5 * one:
                n += 1
        return bytes(out)

    def say(self, data, start=None, pause=0.0):
        """The other side of the serial line sends this"""
        t, one = (self.b.ns if start is None else start) + 100, 1e9 / self.baud
        for c in data:
            for i, b in enumerate([0] + [c >> i & 1 for i in range(8)] + [1]):
                self.b.plan.append((t + i * one, b << full.SER_IN))
            t += (10 + pause) * one
        return t

    def plug_in(self, address=5):
        """What Linux does until the port is there"""
        assert self.read(descriptor(1, 64), stop=1) == full.DEVICE[:8]
        self.reset()
        assert self.write(partner.set_address(address))
        self.address = address
        self.wait(240)                                          # 20 us; a device may take 2 ms (USB 2.0, 9.2.6.3)
        assert self.read(descriptor(1, 18)) == full.DEVICE
        assert self.read(descriptor(2, 9)) == full.CONFIGS[:9]
        assert self.read(descriptor(2, 255)) == full.CONFIGS
        assert self.read(descriptor(3, 255)) is None            # no texts
        assert self.write(request(0, 9, 1))
        self.out_toggle = self.in_toggle = 0
        assert self.write(request(0x21, 0x22, 3))

    # ---- and what goes wrong on a bus, or belongs to others
    def noise(self, r, kind=None):
        """Something that must change nothing. Returns what it was"""
        kind = kind or r.choice(NOISE)
        payload = r.randbytes(r.randrange(1, 9))
        nothing = lambda packet: self._silent(self.send(packet), kind)
        flip = lambda packet: bytes(b ^ (1 << k % 8 if k // 8 == i else 0) for k in [r.randrange(8, 8 * len(packet))] for i, b in enumerate(packet))
        if kind == "sof":
            self.sof()
        elif kind == "other":                                   # a computer talks to another device behind the same hub: we hear only its side
            other = r.choice([a for a in range(1, 128) if a != self.address])
            self.send(usb.token(r.choice(["OUT", "SETUP"]), other, r.randrange(3)))
            nothing(usb.data(r.choice(["DATA0", "DATA1"]), payload))
            self.send(usb.token("IN", other, 1), gap=20)
            self.send(usb.handshake("ACK"), gap=60)
        elif kind == "token":                                   # one bit of a token is wrong: then nothing behind it is for us either
            nothing(flip(usb.token("IN", self.address, r.randrange(3))))
            self.send(flip(usb.token("OUT", self.address, 1)))
            nothing(usb.data(f"DATA{self.out_toggle}", payload))
        elif kind == "data":
            self.send(usb.token("OUT", self.address, 1))
            bad = good = usb.data(f"DATA{self.out_toggle}", payload)
            while bad == good or bad[-2] ^ good[-2] == 1:         # (for the first bit of the checksum see test_no_damaged_bit_gets_through)
                bad = flip(good)
            nothing(bad)
        elif kind == "pid":                                     # the second half of a PID says the first one again
            nothing(bytes([usb.pid_byte("IN") ^ 1 << r.randrange(4, 8)]) + usb.token("IN", self.address, 1)[1:])
        elif kind == "again":                                   # the computer did not hear our ACK and sends the last packet again
            self.send(usb.token("OUT", self.address, 1))
            a = self.answer(self.send(usb.data(f"DATA{self.out_toggle ^ 1}", payload)))
            assert a and a.name in ("ACK", "NAK"), a
        elif kind == "no ack":                                  # we do not hear its ACK
            self.read_text(ack=False)
        elif kind == "endpoint 2":
            assert self.in_(endpoint=2).name == "NAK"
        elif kind == "endpoint 3":
            nothing(usb.token("IN", self.address, 3))
        else:                                                   # half a SYNC, and then nothing
            self._play([(self.b.ns + (3 + i) * BIT, usb.K if i % 2 == 0 else usb.J) for i in range(6)])
            self.wait(20)
            self.send(usb.token("IN", self.address, 1))           # may be lost: only a reset or the end of a packet brings the receiver back. The computer asks three times
            self.wait(40)
        return kind

    def _silent(self, end, kind):
        a = self.answer(end)
        assert a is None, f"an answer to {kind}: {a}"


def traffic(c, r, rounds=60, noise=NOISE):
    """Text both ways, with everything that may lie between two packets. Nothing may be lost, doubled or out of order."""
    sent, said, got, free, asked = bytearray(), bytearray(), bytearray(), 0.0, 0.0
    for _ in range(rounds):
        what = r.randrange(10) if c.b.ns < asked + 200_000 else 5       # drivers ask all the time: five characters can wait, 0.4 ms
        if what < 3:
            text = r.randbytes(r.randrange(1, 9))
            if c.write_text(text):
                sent += text
        elif what < 4 and len(said) == len(got) and c.b.ns > free:
            text = r.randbytes(r.randrange(1, 12))
            said += text
            free = c.say(text)
        elif what < 8:
            got, asked = got + c.read_text(), c.b.ns
        elif what == 8:
            assert c.read(request(0x80, 0, 0, 0, 2)) == b"\0\0"
        elif noise:
            c.noise(r, r.choice(noise))
    for _ in range(200):
        got += c.read_text()
        if len(got) >= len(said) and c.b.ns > free + 20_000:
            break
    c.wait(12 * 10 * 12e6 / c.baud)
    assert bytes(got) == bytes(said), (got.hex(), said.hex())
    assert c.heard() == bytes(sent), (c.heard().hex(), sent.hex())
    assert not c.clash
    return len(sent), len(said)
