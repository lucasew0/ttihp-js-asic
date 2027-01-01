"""An ESC with its motor, written from the public description of (bidirectional) DShot and nothing else. It takes a frame only if every
pulse has the length of the book, for the speed it was made for: no measuring of what happens to come. Strict on purpose."""
import random

GCR = {0x0: "11001", 0x1: "11011", 0x2: "10010", 0x3: "10011", 0x4: "11101", 0x5: "10101", 0x6: "10110", 0x7: "10111",
       0x8: "11010", 0x9: "01001", 0xA: "01010", 0xB: "01011", 0xC: "11110", 0xD: "01101", 0xE: "01110", 0xF: "01111"}
NOTHING = 0xFFF                                                 # the answer of a motor that stands still: 65,408 us


def period(us):
    """microseconds of an electrical turn -> eeemmmmmmmmm, as exact as it goes"""
    if us >= 65408:
        return NOTHING
    e = 0
    while us >> e > 511:
        e += 1
    return e << 9 | us >> e


def answer(value):
    """twelve bits -> the 21 levels of the wire"""
    nibbles = [value >> 8 & 15, value >> 4 & 15, value & 15]
    nibbles.append(15 ^ nibbles[0] ^ nibbles[1] ^ nibbles[2])
    level, out = 0, [0]
    for c in "".join(GCR[n] for n in nibbles):
        level ^= int(c)
        out.append(level)
    return out


class Motor:
    """`kbit`: the speed it was made for. `rate`: clock of its answer against the frame's, `late`: us until the answer, `off`: how much its own clock is off,
    `slack`: how much a pulse may be off. `turn`: what it answers, as twelve bits. `spoil`: a function that changes the levels of an answer"""

    def __init__(s, kbit, rate=1.25, late=30.0, off=0.0, turn=NOTHING, both_ways=True, slack=0.06, spoil=None, mute=False):
        s.mhz = 60 * (1 + off)                                  # its own idea of the chip's clock
        s.T = s.mhz * 1000 / kbit
        s.rate, s.late, s.turn, s.both, s.slack, s.spoil, s.mute = rate, late, turn, both_ways, slack, spoil, mute
        s.active = 0 if both_ways else 1
        s.level, s.pulses, s.fell, s.out, s.frames, s.wrong, s.last, s.armed = 1 - s.active, [], None, None, [], [], None, 0

    def __call__(s, now, level):
        if s.out is not None:
            at, levels = s.out
            k = (now - at) * s.rate / s.T
            if k < 0:
                return None
            if k < len(levels):
                s.level = levels[int(k)]
                return s.level
            s.out, s.pulses, s.level = None, [], 1 - s.active
            return None
        if level != s.level:
            s.level = level
            if level == s.active:
                s.fell = now
            elif s.fell is not None:
                s.pulses.append((s.fell, now - s.fell))
        if s.pulses and level != s.active and now - s.pulses[-1][0] > 1.3 * s.T:
            s.frame(now)
        return None

    def frame(s, now):
        p, s.pulses = s.pulses, []
        why = None
        if len(p) != 16:
            why = f"{len(p)} pulses"
        for (a, _), (b, _) in zip(p, p[1:]):
            if abs(b - a - s.T) > s.slack * s.T:
                why = why or f"a bit of {(b - a) / s.T:.2f}"
        bits = 0
        for _, w in p:
            if abs(w / s.T - .375) > s.slack and abs(w / s.T - .75) > s.slack:
                why = why or f"a pulse of {w / s.T:.2f} bits"
            bits = bits << 1 | (w > .5625 * s.T)
        if not why:
            n = [bits >> k & 15 for k in (12, 8, 4, 0)]
            if n[0] ^ n[1] ^ n[2] ^ n[3] != (15 if s.both else 0):
                why = f"checksum of {bits:04x}"
            if s.last is not None and p[0][0] - s.last < s.T * 16 + 2 * s.mhz:
                why = why or "too soon after the last one"
        if why:
            s.wrong.append((now, why))
            return
        s.last = p[0][0]
        s.frames.append((p[0][0], bits >> 5, bits >> 4 & 1))
        if s.both and not s.mute:
            levels = answer(s.turn(len(s.frames)) if callable(s.turn) else s.turn)
            s.out = (p[-1][0] + s.T + s.late * s.mhz, s.spoil(levels) if s.spoil else levels)


def any_motor(r, kbit, **k):
    """an ESC with a clock, a delay and a speed of its own"""
    return Motor(kbit, rate=r.uniform(1.25, 1.334), late=r.uniform(28, 35), off=r.uniform(-.01, .01), turn=period(r.randrange(40, 65000)), **k)


def motors(seed, kbit, **k):
    r = random.Random(f"{seed}/{kbit}")
    return [any_motor(r, kbit, **k) for _ in range(4)]
