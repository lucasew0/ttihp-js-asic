"""A chip, a flash and an unknown device. No computer.

The flash holds a program that finds out who is there (image 0) and a driver for each device of a library. The chip starts by itself, listens to the
wire, and compares its shortest high and its shortest low with a table. If they are those of a device it knows, the program has the chip read that
device's driver over itself, and from then on an ordinary serial line says what the device says: a word is four hex digits, and a dot ends a message.
If nobody in the library is like that, it goes on listening.

  uio0 to uio3 the flash        uio4 the device        uo0 serial line, 1 Mbit/s, 8N1

The devices are the made-up protocols of idea 58 that talk on one wire, and their drivers are the ones made there."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("", "..", "../fuzz", "../teach", "../washing")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from image import build  # noqa: E402
from flash import Alone, Flash, flash_of  # noqa: E402
from lesson import Lesson  # noqa: E402  (idea 58)
from made_up import Protocol  # noqa: E402
from lib.board import CLOCK_NS, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

WIRE, PAIRS, SLACK = 4, 64, 9                   # highs and lows that are looked at; clocks by which a time may be wrong
EAR, VOICE, REST = 1, 2, 3                      # engines of the driver
PORT = {n: R.eng(e, a) & 0xFF for n, e, a in (
    ("RX0", 0, R.E_RXFIFO), ("RX1", EAR, R.E_RXFIFO), ("CTRL1", EAR, 0), ("STATUS1", EAR, R.E_STATUS), ("TX2", VOICE, R.E_TXFIFO), ("STATUS2", VOICE, R.E_STATUS), ("RX3", REST, R.E_RXFIFO), ("CTRL3", REST, 0))}

EDGES = """
        wait rise l0
        push
        wait fall l0
        push
"""
WHO = """
again:  li   r1, 0xFFFF                 ; the shortest high
        li   r2, 0xFFFF                 ; the shortest low
        ldi  r4, {pairs}
        waitev 1
        in   r3, {TIMER}
        in   r5, {RX0}
look:   waitev 1                        ; it fell
        in   r5, {TIMER}
        in   r6, {RX0}
        mov  r6, r5
        sub  r6, r3
        mov  r3, r5
        mov  r7, r6
        sub  r7, r1
        bcc  high
        mov  r1, r6
high:   waitev 1                        ; it rose
        in   r5, {TIMER}
        in   r6, {RX0}
        mov  r6, r5
        sub  r6, r3
        mov  r3, r5
        mov  r7, r6
        sub  r7, r2
        bcc  low
        mov  r2, r6
low:    addi r4, r4, -1
        bne  look
        ldi  r3, 1                      ; the first driver in the flash
        li   r4, TABLE
entry:  ld   r5, [r4+0]                 ; least high, most high, least low, most low
        beq  again                      ; nobody we know
        mov  r6, r1
        sub  r6, r5
        bcs  next
        ld   r5, [r4+1]
        sub  r5, r1
        bcs  next
        ld   r5, [r4+2]
        mov  r6, r2
        sub  r6, r5
        bcs  next
        ld   r5, [r4+3]
        sub  r5, r2
        bcs  next
        out  r3, {BOOT}
wait:   b    wait                       ; the new program begins with a stop
next:   addi r4, r4, 4
        addi r3, r3, 1
        b    entry
"""
SAY = """
        li   r6, digits
        ldi  r1, 3
message: out r1, CTRL3                  ; wait until the wire has been at rest for long enough
        waitev 8
        in   r5, RX3
        out  r0, CTRL1
stale:  in   r5, STATUS1                ; some go on hearing words when the message is over
        andi r5, 0x20
        beq  fresh
        in   r5, RX1
        b    stale
fresh:  out  r1, CTRL1                  ; and listen from the beginning
        ldi  r4, {count}
word:   waitev 2
        in   r2, RX1
        ldi  r3, 4
digit:  mov  r5, r2
        shri r5, 12
        add  r5, r6
        ld   r5, [r5+0]
        call send
        shli r2, 4
        addi r3, r3, -1
        bne  digit
        addi r4, r4, -1
        bne  word
        li   r5, {dot}
        call send
        b    message
send:   in   r1, STATUS2
        andi r1, 0x40
        bne  send
        out  r5, TX2
        ldi  r1, 3
        ret
digits:
"""


def frame(c):
    return ord(c) << 1 | 0x200


def engine(e, prog, div, shift=0, code=0, lanes=0, sees=14, side=0):
    q = round(div * 256)
    return [("w", R.BANK_BASE + R.STORE_WORDS * e + prog.origin, prog.words),
            ("w", R.eng(e, R.E_START), [prog.origin, prog.wrap_target << 8 | prog.wrap, q >> 8, q & 255, shift, code, lanes, R.lane_in(sees, sees), R.lane_in(sees, sees), side])]


def washed():
    """The chip as after a reset, as part of an image (idea 104): what a program has to begin with that is loaded over another one"""
    from wash import MAILBOX, transfers
    out = [("w", R.glob(R.G_CTRL), [0x6F0]), ("w", R.glob(R.G_PINSEL), [0] * 14)]
    for e in range(4):
        out += [("w", a, w) for a, w in transfers(e)] + [("r", R.eng(e, R.E_RXFIFO), 7)]
    out += [("w", R.SRAM_BASE, MAILBOX), ("w", R.glob(R.G_CTRL), [0x500]), ("r", R.glob(R.G_ID), 1), ("w", R.glob(R.G_CTRL), [0x600]), ("r", R.glob(R.MBOX), 7)]
    return out + [("w", R.glob(c), [0] * 7) for c in (R.CRC0, R.CRC1)] + [("w", R.glob(R.HOST_IRQ), [0])]


def finder(library):
    names = {n: hex(v) for n, v in dict(PORT, TIMER=R.TIMER, BOOT=R.BOOT).items()}
    code, _ = basm(WHO.replace("TABLE", "0").format(pairs=PAIRS, **names))
    code, _ = basm(WHO.replace("TABLE", str(len(code))).format(pairs=PAIRS, **names))
    table = [v for p in library for v in signature(p)] + [0]
    return build([("w", 0, code + table), *engine(0, assemble(EDGES), 1, sees=WIRE), ("w", R.glob(R.G_CTRL), [0x501])])


def driver(p, wash=True):
    lesson = Lesson(p)
    w = lesson.words
    n = w[0] & 0xFF
    code, at = basm(SAY.format(count=p.count, dot=frame(".")), consts=PORT)
    code = code + [frame(c) for c in "0123456789ABCDEF"]
    rest = assemble(f"top: ld y 255\nl: jmp {'!' if p.idle else ''}pin l0 top\njmp y-- l\npush\nhalt")
    first = washed() if wash else []
    ear = [("w", R.BANK_BASE + R.STORE_WORDS * EAR, w[10:10 + n]),
           ("w", R.eng(EAR, R.E_START), [0, *w[1:7], R.lane_in(WIRE, WIRE), R.lane_in(WIRE, WIRE), w[7] >> 4 & 15])]
    return build(first + [("w", 0, code), *ear,
                          *engine(VOICE, assemble("set l0=1\n.wrap_target\nout l0 tsr\n.wrap"), 60, R.shift_cfg(tx_bits=10), lanes=R.lane_cfg({0: {"oe"}})),
                          *engine(REST, rest, max(1, 20 * p.period / CLOCK_NS / 512), sees=WIRE),
                          ("w", R.glob(R.G_PINSEL) + R.uo(0), [R.pinsel(VOICE, 0)]), ("w", R.glob(R.G_CTRL), [0x500 | 1 << VOICE])], at_once=len(first))


def runs(p, rng, n):
    """Lengths of n highs and lows of a device that says one message after the other, in clocks"""
    high, low = [], []
    while min(len(high), len(low)) < n:
        w = p.wave(p.message(rng), rng)
        for (a, (v, *_)), (b, _) in zip(w, w[1:]):
            (high if v else low).append((b - a) / CLOCK_NS)
    return high[:n], low[:n]


def signature(p, cache={}):
    """Between which numbers of clocks the shortest high and the shortest low lie, tried on a hundred looks"""
    if p.name not in cache:
        r = random.Random(p.name)
        looks = [[min(x) for x in runs(p, r, PAIRS - 8)] for _ in range(100)]
        cache[p.name] = [int(f(x)) + s for x in zip(*looks) for f, s in ((min, -SLACK), (max, SLACK))]
    return cache[p.name]


def alike(a, b):
    a, b = signature(a), signature(b)
    return all(a[i] <= b[i + 1] and b[i] <= a[i + 1] for i in (0, 2))


def devices(seed, n):
    """n made-up devices that talk on one wire and that can be told apart"""
    out, i = [], 0
    while len(out) < n:
        i += 1
        p = Protocol(seed, i, (1700, 9000))
        if p.dir != "rx" or p.lanes > 1 or p.period > 18000 or p.width > 16:
            continue
        try:
            Lesson(p)
        except ValueError:
            continue
        if not any(alike(p, q) for q in out):
            out.append(p)
    return out


class Bench(Alone):
    """The device `p` on uio4 says one message after the other, from before the chip has power on"""

    def __init__(self, flash, p, seed):
        self.p, self.r = p, random.Random(seed)
        self.plan, self.said, self.serial, self.level = [], [], [], p.idle
        self.t = -self.r.uniform(0, 1e6)
        super().__init__(flash)
        self.every_clock.append(self.device)

    def device(self, s):
        while not self.plan or self.plan[0][0] <= self.ns:
            if not self.plan:
                bits = self.p.message(self.r)
                wave = [(self.t + t, v[0]) for t, v in self.p.wave(bits, self.r)]
                self.said.append((wave[0][0], bits))
                self.plan = wave
                self.t = wave[-1][0] + self.r.uniform(300e3, 450e3) + 28 * self.p.period
            else:
                self.level = self.plan.pop(0)[1]
        s.uio_in = s.uio_in & ~(1 << WIRE) | self.level << WIRE
        tx = s.uo_out & 1
        if not self.serial or self.serial[-1][1] != tx:
            self.serial.append((self.ns, tx))

    def text(self):
        """What a serial line of 1 Mbit/s with 8N1 reads"""
        out, w, i, free = "", self.serial, 0, 0
        level = lambda t: [v for s, v in w if s <= t][-1]
        for i in range(1, len(w)):
            t, v = w[i]
            if v == 0 and t >= free and w[i - 1][1] and self.ns > t + 10_000 and t > self.up:
                byte = sum(level(t + 1000 * (k + 1.5)) << k for k in range(8))
                out += chr(byte) if level(t + 9500) and not level(t + 500) else "?"
                free = t + 9400
        return out

    up = 0


def visit(library, p, seed, flash=None, limit=4_000_000, want=4):
    """(number of the driver that was read or None, messages that arrived, were they the device's)"""
    b = Bench(flash or Flash(flash_of({0: finder(library), **{1 + i: driver(q) for i, q in enumerate(library)}})), p, seed)
    b.boot()
    while len(b.flash.reads) < 2 and b.n < limit:
        b.clock(1000)
    if len(b.flash.reads) < 2:
        return None, [], False
    b.until(lambda s: b.flash.cs and s.uio_oe != 0xFB, 1_000_000, "the driver")
    n, b.up = b.n, b.ns
    while b.text().count(".") < want and b.n < n + limit:
        b.clock(5000)
    assert not b.flash.wrong, b.flash.wrong[:3]
    number = b.flash.reads[1] >> 12
    lesson = Lesson(library[number - 1])
    got = []
    for m in b.text().split(".")[:-1]:
        try:
            got.append(lesson.got([int(m[i:i + 4], 16) for i in range(0, len(m), 4)]))
        except ValueError:
            got.append(m)
    said = [bits for t, bits in b.said if t > b.up]             # all that came since the driver runs, but for the first one or two
    return number, got, len(got) >= want and got in [said[k:k + len(got)] for k in range(3)]


if __name__ == "__main__":
    seed, n = sys.argv[1] if len(sys.argv) > 1 else "find", int(sys.argv[2]) if len(sys.argv) > 2 else 12
    lib = devices(seed, n)
    for i, p in enumerate(lib):
        number, got, right = visit(lib, p, f"{seed}/{i}")
        print(i + 1, p.family, f"{p.pulse:.0f} ns", signature(p), "read", number, len(got), "messages", "right" if right else "WRONG", flush=True)
