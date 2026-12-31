"""The wire formats of `never.py` in Python, written from the description in IDEAS.md, not from the firmware: the judge of the chip, and the attacker's
knowledge. Times are in clocks of 16.67 ns.

Slot n has four cipher blocks, SPECK32/64 of (n's low word, n's high word * 4 + b): b = 0 format and b = 1 mask with the first key, b = 2 noise, and b = 3
with the second key for the tag. A block (x, y) of the format describes the message on one wire with x, the one on two wires with y:

  bit 0      polarity of the first wire: 1 is turned round      bit 4   the same for the second wire
  bit 1      x: the message on two wires is the real one        y: which of the two wires is the first
  bit 2      code     one wire: 0 serial with a start bit, 1 pulse width    two wires: 0 data and clock, 1 a pulse on one wire for a one, on the other for a zero
  bit 3      least significant bit first
  bits 5-12  x: the wire that is alone, times 3 / 256
  bits 13-15 clocks to an eighth of a bit, minus 2"""

from collections import namedtuple

MARK, REST = 8, 16                      # eighths of a bit
Format = namedtuple("Format", "wires code step turned lsb")        # code: "serial", "width", "clocked", "rails"
CODES = "serial", "width", "clocked", "rails"


def speck(keys, x, y):
    for k in keys:
        x = ((x >> 7 | x << 9) + y & 0xFFFF) ^ k
        y = (y << 2 | y >> 14) & 0xFFFF ^ x
    return x, y


def schedule(key):
    a, k = list(key[:3])[::-1], key[3]
    out = [k]
    for i in range(21):
        a.append((k + (a[i] >> 7 | a[i] << 9) & 0xFFFF) ^ i)
        k = (k << 2 | k >> 14) & 0xFFFF ^ a[-1]
        out.append(k)
    return out


def describe(x, y):
    """(real message, the other one)"""
    alone = (x >> 5 & 0xFF) * 3 >> 8
    pair = [(alone + 1) % 3, (alone + 2) % 3]
    if y >> 1 & 1:
        pair.reverse()
    one = Format((alone,), CODES[x >> 2 & 1], (x >> 13) + 2, (x & 1,), x >> 3 & 1)
    two = Format(tuple(pair), CODES[2 + (y >> 2 & 1)], (y >> 13) + 2, (y & 1, y >> 4 & 1), y >> 3 & 1)
    return (two, one) if x >> 1 & 1 else (one, two)


class Key:
    def __init__(self, key1, key2):
        self.k1, self.k2 = schedule(key1), schedule(key2)

    def block(self, n, b):
        return speck(self.k2 if b == 3 else self.k1, n & 0xFFFF, (n >> 16) * 4 + b & 0xFFFF)

    def formats(self, n):
        return describe(*self.block(n, 0))

    def tag(self, n, c):
        t = self.block(n, 3)
        return speck(self.k2, c[0] ^ t[0], c[1] ^ t[1])

    def seal(self, n, header, word):
        m = self.block(n, 1)
        c = header ^ m[0], word ^ m[1]
        return [*c, self.tag(n, c)[0]]

    def noise(self, n, sealed):
        """The words of the false message: block 2, and the half of the tag's block that is not sent"""
        return [*self.block(n, 2), self.tag(n, sealed)[1]]

    def open(self, n, words):
        """(header, word), or None if the tag is wrong"""
        m = self.block(n, 1)
        plain = words[0] ^ m[0], words[1] ^ m[1]
        return plain if self.seal(n, *plain) == list(words) else None


def bits(words, lsb):
    return [w >> (i if lsb else 15 - i) & 1 for w in words for i in range(16)]


def words(bits_, lsb):
    return [sum(b << (i if lsb else 15 - i) for i, b in enumerate(bits_[k:k + 16])) for k in range(0, len(bits_), 16)]


def draw(f, data):
    """The waveform of a message: [(clocks from the mark, wire, level)]"""
    u, t = f.step, (MARK + REST) * f.step
    out = [(0, w, 0) for w in f.wires] + [(MARK * u, w, z) for w, z in zip(f.wires, f.turned)]

    def put(at, i, v):
        out.append((t + at * u, f.wires[i], v ^ f.turned[i]))
    stream = bits(data, f.lsb)
    if f.code == "serial":
        put(0, 0, 1)
    for k, b in enumerate(stream):
        at = 8 * k
        if f.code == "serial":
            put(at + 8, 0, b)
        elif f.code == "width":
            put(at, 0, 1)
            put(at + (6 if b else 2), 0, 0)
        elif f.code == "clocked":
            put(at, 1, b)
            put(at + 2, 0, 1)
            put(at + 6, 0, 0)
        else:
            put(at, 1 - b, 1)
            put(at + 4, 1 - b, 0)
    end = 8 * len(stream)
    if f.code == "serial":
        put(end + 8, 0, 0)
    if f.code == "clocked":
        put(end, 1, 0)
    return sorted(out, key=lambda e: e[0])


def edges_of(f, wave, start):
    """[(clocks from the mark, 0 or 1 for first or second wire, level as the message means it)] without what is no change"""
    out, now = [], [None] * 3
    for t, w, v in wave:
        if w in f.wires and v != now[w]:
            now[w] = v
            out.append((t - start, f.wires.index(w), v ^ f.turned[f.wires.index(w)]))
    return out


def judge(f, wave, start, slack=1.5):
    """A strict reader: the three words if every edge of the message is where the format says, else a complaint. `slack` in clocks."""
    u, seen = f.step, [e for e in edges_of(f, wave, start) if e[0] >= 0]
    begin = (MARK + REST) * u
    lines = []
    for i in range(len(f.wires)):
        lines.append([(t, v) for t, k, v in seen if k == i])

    def level(i, t):
        v = 0
        for at, x in lines[i]:
            if at > t:
                break
            v = x
        return v
    got = []
    for k in range(48):
        at = begin + 8 * k * u
        if f.code == "serial":
            got.append(level(0, at + 12 * u))
        elif f.code == "width":
            got.append(level(0, at + 4 * u))
        elif f.code == "clocked":
            got.append(level(1, at + 4 * u))
        else:
            got.append(level(0, at + 2 * u))
    data = words(got, f.lsb)
    # the exact waveform of these words, with this wire's own resting levels, must be what is on the wires
    want = edges_of(f, draw(f, data), 0)
    for i in range(len(f.wires)):
        a = [(t, v) for t, k, v in seen if k == i and t > 0]
        b = [(t, v) for t, k, v in want if k == i and t > 0]
        if len(a) < len(b) or any(x[1] != y[1] or abs(x[0] - y[0]) > slack for x, y in zip(a, b)):
            j = next((j for j, (x, y) in enumerate(zip(a, b)) if x[1] != y[1] or abs(x[0] - y[0]) > slack), len(a))
            return f"wire {f.wires[i]} ({f}): edge {j} of {len(b)} is {a[j:j + 1]}, not {b[j:j + 1]}"
        if len(a) > len(b) and a[len(b)][0] < 4200:             # the wires are given back later
            return f"wire {f.wires[i]} ({f}): one edge more, {a[len(b)]}"
    return data
