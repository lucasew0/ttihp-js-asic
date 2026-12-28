"""Mends a damaged message with the protocol's own checksum, on the chip.

A short pulse on the wire flips one received bit, or two neighbours, or with NRZI always two neighbours. A CRC of 16 bits differs for
every such place in a message of up to 32,767 bits, so the byte-engine walks back from the end of the message until the difference that
it sees belongs to the place it is at, and flips the bit back. dump1090 (S. Sanfilippo) does this for aircraft radio with a table; the
method is Meggitt's, 1961."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../cores", "../fuzz")]

import test_cores as cores  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from lib.board import R  # noqa: E402

CLOCK = 1e3 / 60
LOG, LOG_END = 128, 512
BAD = 0xFFFF

# A frame starts with a falling edge; {n} bits follow at 8 ticks each, read in the middle.
LISTEN = """
.wrap_target
start:  wait high l0
        wait fall l0 [2]
        crcinit rx
        ld x {last}
        nop [6]
bit:    in l0 crc {dec}[6]
        jmp x-- bit
        {push}
.wrap
"""

FRAME = """
RX  = 0x0D
CRC = 0x95
        li   r6, LOG
frame:  mov  r4, r6
        ldi  r3, WORDS
word:   waitev 1
        in   r1, RX
        addi r4, r4, 1
        st   r1, [r4]
        addi r3, r3, -1
        bne  word
        in   r2, CRC
        li   r1, GOOD
        xor  r2, r1                 ; what the damage did to the checksum
        beq  done                   ; status 0: undamaged
{passes}
        ldi  r2, 0
        addi r2, r2, -1             ; status: cannot be mended
        b    done

; does a flip of the last bit, or the one before, ... do that? r5: what the flip at bit r3 (from 1) does
walk:   li   r1, POLY
w1:     mov  r4, r5
        xor  r4, r2
        beq  w3
        add  r5, r5
        bcc  w2
        xor  r5, r1
w2:     addi r3, r3, -1
        bne  w1
w3:     cmpi r3, 0
        ret

; status: the first bit that was flipped back, from 1; with 0x100: two of them
mend1:  mov  r2, r3
        call flip
        b    done
mend2:  ldi  r2, 1
        shli r2, 8
        or   r2, r3
        call flip
        mov  r3, r2
        andi r3, 0xFF
        addi r3, r3, 1
        call flip
done:   st   r2, [r6]
        addi r6, r6, WORDS+1
        b    frame

; flip bit r3 (from 1) of the message
flip:   addi r3, r3, -1
        mov  r4, r3
        shri r4, 4
        ldi  r5, 15
        cmpi r4, WORDS-1
        bne  f1
        ldi  r5, REST-1             ; the last word is not full
f1:     andi r3, 15
        sub  r5, r3
        ldi  r1, 1
        shl  r1, r5
        add  r4, r6
        ld   r5, [r4+1]
        xor  r5, r1
        st   r5, [r4+1]
        ret
"""

# The same for a chip whose checksum unit can search by itself (patch 33): the second unit does it, so the first can take the next message.
# Checksums of up to 32 bits.
FRAME_SEARCH = """
RX  = 0x0D
CRC = 0x95
VALUE = 0xA5
AIM = 0xA3
SEARCH = 0xA7
        li   r6, LOG
frame:  mov  r4, r6
        ldi  r3, WORDS
word:   waitev 1
        in   r1, RX
        addi r4, r4, 1
        st   r1, [r4]
        addi r3, r3, -1
        bne  word
{compare}
{passes}
        ldi  r2, 0
        addi r2, r2, -1             ; status: cannot be mended
        b    done
; status: the first bit that was flipped back, from 1; with 0x100: two of them
""" + FRAME[FRAME.index("mend1:"):]


class Format:
    """{start bit} {n message bits} {width checksum bits}, most significant bit of the checksum first."""

    def __init__(self, data_bits, width, poly, init=0, xorout=0, nrzi=False):
        self.n, self.width, self.poly, self.init, self.xorout, self.nrzi = data_bits, width, poly, init, xorout, nrzi
        self.bits = data_bits + width
        self.span = 16 if width <= 16 else 32                   # the unit works with so many bits, the checksum in the upper ones
        self.left = poly << self.span - width

    def step(self, crc, bit=0):
        crc ^= bit << self.span - 1
        return (crc << 1 ^ (self.left if crc >> self.span - 1 else 0)) & (1 << self.span) - 1

    def crc(self, bits):
        c = self.init << self.span - self.width
        for b in bits:
            c = self.step(c, b)
        return c

    def frame(self, data):
        check = (self.crc(data) >> self.span - self.width) ^ self.xorout
        return list(data) + [check >> i & 1 for i in reversed(range(self.width))]

    @property
    def good(self):
        return self.crc(self.frame([0] * self.n))

    def levels(self, frame):
        if not self.nrzi:
            return [0] + frame
        out = [0]
        for b in frame:
            out.append(out[-1] ^ 1 ^ b)                         # a 0 is a change
        return out


def program(f, mending=True, search=False):
    one = f.step(1 << f.span - 1)                                        # what a flip of the last bit does
    two = one ^ f.step(one)
    passes = "\n".join(f"        ldi  r3, {f.bits - k}\n        li   r5, {(one, two)[k]}\n        call walk\n        bne  mend{k + 1}"
                       for k in ((1,) if f.nrzi else (0, 1)) if mending)
    text = FRAME.format(passes=passes)
    if search:
        halves = range(f.span // 16)
        compare = "\n".join(f"        in r{2 + h}, CRC+{h}\n        li r1, {f.good >> 16 * h & 0xFFFF}\n        xor r{2 + h}, r1" for h in halves)
        compare += "\n        or r3, r2\n        beq done" if f.span == 32 else "\n        beq done"
        # aim first: r2 and r3 are free afterwards
        compare += "".join(f"\n        out r{2 + h}, AIM+{h}" for h in halves).replace("out r3", "out r5")
        compare = compare.replace("        or r3, r2", "        mov r5, r3\n        or r3, r2")
        passes = "\n".join("\n".join(f"        li r1, {(one, two)[k] >> 16 * h & 0xFFFF}\n        out r1, VALUE+{h}" for h in halves)
                           + f"\n        ldi r3, {f.bits - k}\n        out r3, SEARCH\nlook{k}: in r3, SEARCH\n        bmi look{k}\n        bne mend{k + 1}"
                           for k in ((1,) if f.nrzi else (0, 1)) if mending)
        text = FRAME_SEARCH.format(compare=compare, passes=passes).replace("CRC+0", "CRC").replace("AIM+0", "AIM").replace("VALUE+0", "VALUE")
        text = text.replace("CRC+1", "0x96").replace("AIM+1", "0xA4").replace("VALUE+1", "0xA6")
    words = (f.bits + 15) // 16
    for k, v in {"WORDS+1": words + 1, "WORDS-1": words - 1, "REST-1": (f.bits - 1) % 16, "WORDS": words}.items():
        text = text.replace(k, str(v))
    return basm(text, consts=dict(LOG=LOG, GOOD=f.good & 0xFFFF, POLY=f.left & 0xFFFF))[0]


def split(v):
    return [v & 0xFFFF, v >> 16]


class Listener:
    """The chip on a wire that carries frames of one format, `bit_ns` a bit."""

    def __init__(self, f, bit_ns, mending=True, search=False):
        self.f, self.bit, self.b = f, bit_ns, cores.bench_chip()
        self.b.ui = 1
        text = LISTEN.format(last=f.bits - 1, dec="dec " if f.nrzi else "", push="push" if f.bits % 16 else "")
        self.b.setup_engine(0, assemble(text), div=round(bit_ns / 8 / CLOCK), shift=R.shift_cfg(rx_bits=0, rx_lsb=False, autopush=True, autopull=False),
                            code=R.code_cfg(rx="nrzi" if f.nrzi else "raw"), lanein0=R.lane_in(R.ui(0)))
        self.b.write(R.glob(R.CRC0), [f.span - 1 | 1 << 6 | 0 << 7 | 1 << 9, *split(f.left), *split(f.init << f.span - f.width), 0, 0])
        if search:
            self.b.write(R.glob(R.CRC1), [f.span - 1 | 1 << 11, *split(f.left)])
        image = program(f, mending, search)
        assert len(image) <= LOG, len(image)
        self.size, self.b_image = (f.bits + 15) // 16 + 1, image
        self.b.write(R.SRAM_BASE, image)
        self.most = (LOG_END - LOG) // self.size

    def play(self, waves, rest_bits=0):
        """`waves`: for each frame its edges [(ns from its start, level)]. Returns [(status, message bits)]."""
        out = []
        for at in range(0, len(waves), self.most):
            some = waves[at:at + self.most]
            self.b.write(R.glob(R.G_CTRL), 0x600)                # stop, and begin at word 0
            while self.b.read(R.eng(0, R.E_STATUS)) & 0x20:
                self.b.read(R.eng(0, R.E_RXFIFO))
            self.b.write(R.SRAM_BASE, self.b_image)
            self.b.write(R.SRAM_BASE + LOG, [0xDEAD] * (len(some) * self.size))
            self.b.write(R.glob(R.G_CTRL), 0x101)
            self.b.clock(200)
            for wave in some:
                start = self.b.ns + 2 * self.bit
                for t, v in wave + [((self.f.bits + 1) * self.bit, 1)]:
                    while self.b.ns < start + t:
                        self.b.clock()
                    self.b.ui = v
                self.b.clock(round(self.bit * max(rest_bits, 2) / CLOCK))
            self.b.clock(100 * self.f.bits)
            for i in range(len(some)):
                w = self.b.read(R.SRAM_BASE + LOG + i * self.size, self.size)
                bits = [w[1 + k // 16] >> (15 - k % 16 if k // 16 < self.size - 2 else (self.f.bits - 1) % 16 - k % 16) & 1 for k in range(self.f.bits)]
                out.append((w[0], bits))
        return out


def wave(f, frame, bit_ns, pulses=()):
    """Edges of a frame. `pulses`: (start, length) in bits, for that long the wire shows the opposite."""
    levels = f.levels(frame)
    times = {0.0} | {float(i) for i in range(len(levels))} | {t for a, n in pulses for t in (a, a + n)}
    out = []
    for t in sorted(t for t in times if 0 <= t < len(levels)):
        v = levels[int(t)] ^ sum(a <= t < a + n for a, n in pulses) & 1
        if not out or out[-1][1] != v:
            out.append((t * bit_ns, v))
    return out


def twins(f, a, b, bits=None):
    """The share of places where a pulse over `a` bits changes the checksum just as one over `b` bits does somewhere else in the message. There
    a mender can't tell them apart. With NRZI a pulse turns the bits at its two ends, otherwise all that it covers."""
    n, x = bits or f.bits, [f.step(1 << f.span - 1)]
    while len(x) < n:
        x.append(f.step(x[-1]))

    def change(k, i):
        out = x[i] ^ x[i + k] if f.nrzi else 0
        for j in range(0 if f.nrzi else k):
            out ^= x[i + j]
        return out
    places = [range(n - k + (not f.nrzi)) for k in (a, b)]
    seen = {}
    for i in places[1]:
        seen.setdefault(change(b, i), []).append(i)
    return sum(any(a != b or j != i for j in seen.get(change(a, i), [])) for i in places[0]) / len(places[0])


def pulses(rng, bits, often, length):
    """At random places; `often`: the average number in a frame, `length`: the average in bits."""
    out, t = [], 0.0
    while True:
        t += rng.expovariate(often / bits)
        if t >= bits + 1:
            return out
        out.append((t, rng.expovariate(1 / length)))


def judge(f, frames, results):
    """(right, wrong ones that were accepted, not accepted)"""
    right = sum(s != BAD and b == x for (s, b), x in zip(results, frames))
    wrong = sum(s != BAD and b != x for (s, b), x in zip(results, frames))
    return right, wrong, len(frames) - right - wrong
