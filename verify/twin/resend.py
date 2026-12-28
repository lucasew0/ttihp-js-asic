"""python twin/resend.py [--count N] [--seed S]: a message goes out while one stored bit is turned over. Does it arrive?

The byte-engine keeps the program, the settings and the message. It loads engine 0 (engine 1 copies it) and sends; when the
two differ, it loads them again and sends the message again, without the host. Control: the same without the copy."""

import argparse
import random
import tempfile

import duty
from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from flips import SRC, place

SEND = assemble("""
        set l0=1
.wrap_target
        pull block
        out l0 0 [5]
        ld x 7
bit:    nop
        out l0 tsr [5]
        jmp x-- bit
        out l0 1 [7]
.wrap""")
BIT = 8 * 3                                                         # clocks
FIRMWARE = """
        STATUS = 0x0B
        TXFIFO = 0x0C
        GCTRL = 0x80
        TWIN = 0xBA
        HOST_IRQ = 0xB2
again:  li   r1, MODE               ; both engines start afresh
        out  r1, TWIN
        li   r2, 0x4000             ; the program
        li   r3, PROGRAM
        li   r4, SIZE
        call copy
        li   r2, 0x8001             ; the settings
        li   r3, SETTINGS
        ldi  r4, 10
        call copy
        ldi  r1, 1
        out  r1, GCTRL
        li   r4, 160                ; three characters of silence end what was broken off
quiet:  addi r4, r4, -1
        bne  quiet
        li   r3, MESSAGE
        li   r4, COUNT
next:   in   r1, TWIN               ; do they still agree?
        shri r1, 8
        andi r1, 1
        bne  again
        in   r1, STATUS
        andi r1, 0x40
        bne  next                   ; queue full
        ld   r1, [r3+0]
        out  r1, TXFIFO
        addi r3, r3, 1
        addi r4, r4, -1
        bne  next
        li   r4, 420                ; until the last character is out
last:   in   r1, TWIN
        shri r1, 8
        andi r1, 1
        bne  again
        addi r4, r4, -1
        bne  last
        ldi  r1, 1
        out  r1, HOST_IRQ
        halt
copy:   ld   r1, [r3+0]
        st   r1, [r2+0]
        addi r2, r2, 1
        addi r3, r3, 1
        addi r4, r4, -1
        bne  copy
        ret
"""


def crc8(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c << 1 ^ (0x07 if c & 0x80 else 0)) & 0xFF
    return c


def frames(pins, end):
    """What an ordinary serial receiver hears on uo[0]: messages, divided by silence of more than two characters"""
    edges = [(n, p[0] & 1) for n, p in pins]
    level = lambda t: next((v for n, v in reversed(edges) if n <= t), 1)
    out, now, t, last = [], [], next((n for n, v in edges if v), 0), 0
    falls = [n for (n, v), (_, before) in zip(edges[1:], edges) if before and not v]
    for n in falls:
        if n < t:
            continue
        if level(n + BIT // 2):                                     # a spike, no start bit
            continue
        if now and n - last > 20 * BIT:
            out.append(now)
            now = []
        byte = sum(level(n + BIT // 2 + BIT * (k + 1)) << k for k in range(8))
        now.append(byte if level(n + BIT // 2 + 9 * BIT) else None)
        t = last = n + 9 * BIT + BIT // 2
    return out + [now]


class Sender(duty.Bench):
    def start(self, message, twins):
        s = self.s
        s.restore(self.fresh)
        self.n, self.flip, self.noticed, self.pins = 0, None, 0, [(0, None)]
        s.on, s.uio_in, s.ui_in, s.rst_n = 0, 255, 1 << 6, 0
        self.clock(4)
        s.rst_n = 1
        self.clock(4)
        data = message + [crc8(message)]
        settings = [SEND.start, SEND.wrap_target << 8 | SEND.wrap, 3, 0, R.shift_cfg(8, 8, autopull=False, autopush=False), 0,
                    R.lane_cfg({0: {"oe"}}), 0, 0, 0]
        at = 0x100
        names = dict(MODE=0x11 if twins else 0, PROGRAM=at, SIZE=len(SEND.words), SETTINGS=at + 32, MESSAGE=at + 48, COUNT=len(data))
        self.write(0, *basm(FIRMWARE, consts=names)[0])
        self.write(at, *SEND.words)
        self.write(at + 32, *settings)
        self.write(at + 48, *data)
        self.write(R.glob(R.G_PINSEL + R.uo(0)), R.pinsel(0, 0))
        self.write(R.glob(R.G_CTRL), 0x100)
        self.ready, self.started = s.snapshot(), self.n

    def send(self, flip=None, limit=40000):
        """(clocks, messages with the right check byte, clock on which a difference was seen)"""
        self.s.restore(self.ready)
        self.n, self.flip, self.noticed, self.pins = self.started, flip, 0, [(0, (63, 0, 0))]
        while not self.s.uo_out >> 6 & 1 and self.n < self.started + limit:
            self.clock(8)
        self.clock(200)
        heard = [f for f in frames(self.pins, self.n) if len(f) > 1 and None not in f and crc8(f[:-1]) == f[-1]]
        return self.n - self.started, [f[:-1] for f in heard], self.noticed


def trial(bench, rng, count, twins):
    lost = again = done = 0
    slow = []
    for _ in range(count):
        message = [rng.getrandbits(8) for _ in range(8)]
        bench.start(message, twins)
        calm, heard, seen = bench.send()
        assert heard == [message] and not seen, (message, heard, seen)
        spot, where = place(rng, bench.places, "01" if twins else "0")
        clocks, heard, seen = bench.send((rng.randrange(bench.started + 1500, bench.started + calm - 200), *spot))
        lost += message not in heard
        again += bool(seen)
        done += clocks < 40000
        if seen:
            slow.append(clocks - calm)
    return dict(sent=count, lost=lost, sent_again=again, firmware_finished=done, longest_delay=max(slow, default=0))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=400)
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        b = Sender(SRC, folder)
        for twins in (True, False):
            print("with a copy   " if twins else "without a copy", trial(b, random.Random(a.seed), a.count, twins))
