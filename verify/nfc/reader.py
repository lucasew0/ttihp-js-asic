"""The other side: a strict NFC reader, written from the standard (ISO 14443-2 and -3, type A) and from NFC Forum's type 2 tag, not from the tag's program.

It has its own clock, sends its commands as pauses of the field, and looks at the answer in its own grid: the first cell must begin within `LATE` of the
moment that the standard gives, every bit must have eight or nought loaded cells in the right half, parity and checksum must be right."""

import random

FC = 13.56e6
LATE = 400                                          # ns. An answer may come up to 0.4 us after its moment, never before


GAP = 1172 / FC * 1e9                               # ns. The least that a reader waits after an answer


class Wrong(Exception):
    pass


def crc(data):
    c = 0x6363
    for b in data:
        b ^= c & 0xFF
        b = (b ^ b << 4) & 0xFF
        c = (c >> 8) ^ b << 8 ^ b << 3 ^ b >> 4
    return bytes([c & 255, c >> 8])


def frame(data, short=False, parity=True):
    """The bits of a message: start, bytes (lowest bit first) with odd parity, end"""
    bits = [0]
    for b in data:
        eight = [b >> i & 1 for i in range(7 if short else 8)]
        bits += eight + ([1 - sum(eight) % 2] if not short and parity else [])
    return bits + [0]


def pauses(bits):
    """Modified Miller: at which bit times the field is switched off. A 1: in the middle of the bit; a 0 after a 0: at its beginning; a 0 after a 1: not"""
    out, last = [], 0
    for i, b in enumerate(bits):
        if b:
            out.append(i + 0.5)
        elif not last:
            out.append(float(i))
        last = b
    return out


class Reader:
    """`ppm`: how far its crystal and the chip's differ. `width`: ns that the detector sees a pause for; `slope`: jitter of its edges in ns.
    `own`: how often the detector sees the chip's own load as a pause, as it may on a real coil"""

    def __init__(self, board, field, load, seed=0, ppm=None, width=None, slope=20, own=0.5):
        self.b, self.r = board, random.Random(f"reader/{seed}")
        self.field, self.load, self.own, self.slope = field, load, own, slope
        self.ppm = self.r.uniform(-100, 100) if ppm is None else ppm
        self.width = self.r.uniform(2060, 2990) if width is None else width
        self.bit = 128 / FC * 1e9 * (1 + self.ppm * 1e-6)
        self.off = []                               # when the field is off: (from, to) in ns
        self.err = []                               # of every first cell, in ns after its moment
        self.edges = []
        self.waits = []                             # how many bit times each answer took
        self.free = 0                               # from when on the reader may speak again
        self.every = lambda s: None

    def run(self, until):
        """Until that moment in ns; -> the moments at which the load goes on and off"""
        s, b, out = self.b.sim, self.b, []
        was = s.uio_out >> self.load & 1
        while b.ns < until:
            now = b.ns
            while self.off and self.off[0][1] <= now:
                self.off.pop(0)
            on = not (self.off and self.off[0][0] <= now)
            if was and on:                    # loaded: the detector's voltage may fall below the pin's level
                on = self.r.random() >= self.own
            s.uio_in = (s.uio_in & ~(1 << self.field)) | on << self.field
            self.every(s)
            b.clock()
            v = s.uio_out >> self.load & 1 if s.uio_oe >> self.load & 1 else 0
            if v != was:
                out.append((b.ns, v))
                was = v
        return out

    def send(self, bits):
        """-> the end of the last pause"""
        self.run(self.free)
        t0 = max(self.b.ns, self.free) + self.r.uniform(0, 1000)
        jit = lambda: self.r.gauss(0, self.slope)
        for p in pauses(bits):
            a = t0 + p * self.bit
            self.off.append((a + jit(), a + self.width + jit()))
        self.last = a + self.width
        return self.last

    def ask(self, data, short=False, wait=9, **k):
        """Sends, and reads the answer. `wait`: bit times until the answer must begin; None: any later moment of the grid will do"""
        bits = frame(data, short, **k)
        end = self.send(bits)
        moment = end + ((84 if bits[-2] else 20) / 128) * self.bit
        first = moment + 9 * self.bit
        seen = []
        limit = first + (2 if wait else 200) * self.bit
        while not seen and self.b.ns < limit:
            seen += self.run(self.b.ns + 1000)
        if not seen:
            return None
        while True:                                 # to the first two bits without load
            seen += self.run(self.b.ns + 2 * self.bit)
            if seen[-1][0] < self.b.ns - 2 * self.bit + 1:
                break
        self.free = seen[-1][0] + GAP
        n = round((seen[0][0] - moment) / self.bit - 0.02)
        late = seen[0][0] - moment - n * self.bit
        self.err.append(late)
        self.waits.append(n)
        if n < 9 or (wait and n != wait) or not 0 <= late <= LATE:
            raise Wrong(f"answer begins {late:.0f} ns off, {n} bits after")
        return self.demod(seen)

    def demod(self, seen):
        t0, cell, out = seen[0][0], self.bit / 16, []
        ons = [(a[0] - t0, b[0] - t0) for a, b in zip(seen[::2], seen[1::2])]
        for i, (a, b) in enumerate(ons):
            if abs((b - a) - cell) > cell / 3:
                raise Wrong(f"a load of {b - a:.0f} ns")
        k = 0
        while ons:
            half = [[], []]
            while ons and ons[0][0] < (k + 1) * self.bit - cell / 2:
                a, b = ons.pop(0)
                c = (a - k * self.bit) / cell
                self.edges.append((c - round(c)) * cell)
                if abs(c - round(c)) > 0.4 or round(c) % 2:
                    raise Wrong(f"a load {c:.2f} cells into bit {k}")
                half[round(c) >= 8].append(round(c) % 8)
            if sorted(map(len, half)) != [0, 4]:
                raise Wrong(f"bit {k} is neither 0 nor 1: {half}")
            out.append(int(len(half[0]) == 4))
            k += 1
        if out[0] != 1:
            raise Wrong("no start")
        bits, data = out[1:], []
        if len(bits) % 9:
            raise Wrong(f"{len(bits)} bits")
        for i in range(0, len(bits), 9):
            if sum(bits[i:i + 9]) % 2 == 0:
                raise Wrong("parity")
            data.append(sum(b << j for j, b in enumerate(bits[i:i + 8])))
        return bytes(data)

    def rest(self, us):
        self.run(self.b.ns + us * 1000)

    def checked(self, data, wait=None):
        """A command with checksum, whose answer has one too"""
        got = self.ask(bytes(data) + crc(data), wait=wait)
        if got is None:
            return None
        if crc(got[:-2]) != got[-2:]:
            raise Wrong("checksum")
        return got[:-2]

    def find(self, wake=False):
        """Looks for a tag as the standard says -> its number, or None. (Twice: one that is being spoken to only lies down at the first call)"""
        got = self.ask([0x52 if wake else 0x26], short=True) or self.ask([0x52 if wake else 0x26], short=True)
        if got is None:
            return None
        if got[1] or bin(got[0] & 31).count("1") != 1:
            raise Wrong(f"ATQA {got.hex()}")
        uid = b""
        for sel in (0x93, 0x95, 0x97)[:(got[0] >> 6) + 1]:
            part = self.ask([sel, 0x20])
            if part is None or len(part) != 5 or part[0] ^ part[1] ^ part[2] ^ part[3] ^ part[4]:
                raise Wrong(f"number {part}")
            sak = self.checked([sel, 0x70, *part], wait=9)
            if sak is None or len(sak) != 1:
                raise Wrong("not chosen")
            if not sak[0] & 4:
                if sak[0] & 0x60:
                    raise Wrong("not a type 2 tag")
                return uid + part[:4]
            if part[0] != 0x88:
                raise Wrong("no cascade mark")
            uid += part[1:4]
        raise Wrong("number does not end")

    def pages(self, n):
        got = self.checked([0x30, n])
        if got is None or len(got) != 16:
            raise Wrong(f"page {n}: {got}")
        return got

    def message(self):
        """The NDEF message of a type 2 tag, as a phone reads it"""
        cc = self.pages(3)
        if cc[0] != 0xE1 or cc[1] >> 4 != 1:
            raise Wrong("not an NDEF tag")
        size, data, page = cc[2] * 8, cc[4:], 7
        while len(data) < size:
            data += self.pages(page)
            page += 4
            if data[0] == 3 and len(data) >= data[1] + 2:
                return data[2:2 + data[1]]
        raise Wrong("no message")

    def halt(self):
        if self.ask(bytes([0x50, 0]) + crc([0x50, 0])) is not None:
            raise Wrong("answers a halt")
        self.rest(1000)


def url(message):
    """The address in a message with one URI record"""
    flags, tl, pl, kind, *rest = message
    if flags != 0xD1 or tl != 1 or kind != ord("U") or pl != len(rest):
        raise Wrong("not one short URI record")
    return {0: "", 1: "http://www.", 2: "https://www.", 3: "http://", 4: "https://"}[rest[0]] + bytes(rest[1:]).decode()


assert crc([0, 0]) == bytes([0xA0, 0x1E]) and crc([0x12, 0x34]) == bytes([0x26, 0xCF])          # the examples in the standard, Annex B
