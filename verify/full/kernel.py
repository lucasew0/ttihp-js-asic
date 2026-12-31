"""python full/kernel.py [-v]: an unchanged Linux kernel as the computer.

As in linux/run.py: an Ubuntu kernel in QEMU, whose USB transfers a host controller of ours carries out on the simulated chip's wires. Its own driver
cdc-acm makes /dev/ttyACM0 of the chip, and a small program there writes lines into it and reads what a device at the serial line says."""

import os
import random
import re
import select
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../linux")]

import computer  # noqa: E402
import run as bench  # noqa: E402
from computer import Computer  # noqa: E402

MODULES = ["usbip-core", "vhci-hcd", "cdc-acm"]


class Port(bench.Bridge):
    """Where linux/run.py has the mouse. A device that hears a whole line (its first byte is the length) says it backwards"""

    def __init__(self, link, reports, talk=print, **clock):
        self.u, self.link, self.talk = computer.partner, link, talk
        self.h = Computer(**clock)
        self.waiting, self.log, self.fresh, self.done, self.most = [], [], True, 0, 0
        self.parts = {}

    def control(self, setup, data):
        if not data:
            out = super().control(setup, data)
            self.h.wait(240)                                    # a new address counts from here on
            return out
        assert self.h.out("SETUP", "DATA0", setup) == "ACK"     # the kernel tells the baud rate: seven bytes to endpoint 0
        assert self.h.out("OUT", "DATA1", data) == "ACK" and len(data) < 9
        r = self.h.in_()
        self.log.append((setup.hex(), 0, data.hex()))
        return (0, b"") if (r.name, r.payload) == ("DATA1", b"") else (bench.EPIPE, b"")

    def device(self):
        if self.h.serial[-1][0] > self.h.b.ns - 100_000:        # it may be in the middle of a character
            return
        said = self.h.heard()[self.done:]
        if said and len(said) > said[0]:
            self.h.say(said[1:1 + said[0]][::-1])
            self.done += 1 + said[0]

    def serve(self):
        """Until the kernel hangs up. Every transfer that waits gets its turn, as in a frame of a real port"""
        while True:
            while select.select([self.link], [], [], 0 if self.waiting else None)[0]:
                try:
                    head = self.take(48)
                except (EOFError, ConnectionError):
                    return
                command, seq, _, inward, ep = struct.unpack(">5I", head[:20])
                if command == bench.UNLINK:
                    other = struct.unpack(">I", head[20:24])[0]
                    found = [w for w in self.waiting if w[0] == other]
                    self.waiting = [w for w in self.waiting if w[0] != other]
                    self.link.sendall(struct.pack(">5I i 24x", bench.RET_UNLINK, seq, 0, 0, 0, bench.ECONNRESET if found else 0))
                    continue
                length = struct.unpack(">I", head[24:28])[0]
                data = b"" if inward else self.take(length)
                if ep == 0:
                    status, got = self.control(head[40:48], data)
                    self.reply(seq, status, got, None if inward else len(data))
                else:
                    self.waiting.append((seq, ep, bool(inward), length, data))
                if not ep and head[41] == 9:                    # SET_CONFIGURATION: the packets begin with DATA0 again
                    self.h.out_toggle = self.h.in_toggle = 0
            self.h.sof()
            self.device()
            for key in ((1, True), (1, False), (2, True)):
                mine = [w for w in self.waiting if (w[1], w[2]) == key]
                if mine:
                    self.one(*mine[0])
            self.h.wait(200)

    def one(self, seq, ep, inward, length, data):
        """One packet of a transfer. It ends when all bytes are there, or with a packet that is not full"""
        if ep == 2:
            assert self.h.in_(endpoint=2).name == "NAK"
            return
        part = self.parts.setdefault(seq, bytearray() if inward else bytearray(data))
        if inward:
            r = self.h.in_(endpoint=1)
            if r.name == "NAK":
                return
            assert r.name == f"DATA{self.h.in_toggle}", r
            self.h.in_toggle ^= 1
            part += r.payload
            if len(r.payload) == 8 and len(part) < length:
                return
            self.reply(seq, 0, bytes(part))
        else:
            if not self.h.write_text(bytes(part[:8])):
                return
            del part[:8]
            if part:
                return
            self.reply(seq, 0, b"", length)
        self.most = max(self.most, *self.h.turnaround)
        self.waiting = [w for w in self.waiting if w[0] != seq]
        del self.parts[seq]


def linux(lines, seconds=8, talk=lambda *_: None, **clock):
    """(what each line's answer was, everything the kernel and the program printed, control transfers, the port)"""
    ports, before = [], bench.MODULES

    def port(*a, **k):
        ports.append(Port(*a, **k))
        return ports[0]
    script = ",".join('{' + ",".join(map(str, bytes([len(x)]) + x)) + '}' for x in lines)
    bench.MODULES = MODULES
    try:
        text, log = bench.linux(None, seconds=seconds, talk=talk, bridge=port, flags=("-DSPEED=2", f"-DSERIAL={script}"), **clock)
    finally:
        bench.MODULES = before
    return [bytes.fromhex(x) for x in re.findall(r"BENCH answer \d+ ([0-9a-f]*)", text)], text, log, ports[0]


def texts(seed="full", n=24):
    r = random.Random(seed)
    return [r.randbytes(k) for k in list(range(1, 18)) + [r.randrange(18, 120) for _ in range(n - 17)]]


if __name__ == "__main__":
    lines = texts()
    got, text, log, port = linux(lines, talk=print if "-v" in sys.argv else lambda *_: None)
    print("\n".join(x for x in text.splitlines() if re.search(r"usb 1|cdc|ACM|BENCH(?! answer)" if "-v" not in sys.argv else r"BENCH|usb|cdc|vhci", x)))
    print(f"{sum(a == b[::-1] for a, b in zip(got, lines))} of {len(lines)} lines came back right, the latest answer after {port.most:.1f} bits")
