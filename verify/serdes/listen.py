"""The chip RECEIVES 8b/10b by program alone (idea 79), from one pin, without a clock and without knowing where a symbol begins.

  engine 1  looks for the comma (0011111 or 1100000) at every bit with the reflex table and raises uo1 when it has seen one
  engine 0  cuts the line into words of ten bits; when uo1 rises it starts a new word right after the comma's symbol
  byte-engine  two table look-ups a symbol: 6 bits to 5, then 4 bits to 3, the running disparity picks the table
  engine 2  sends what was decoded out on uo2 (data) and uo3 (clock): the byte, then whether it is a control symbol, then whether it was wrong

Both line engines let every edge of the line restart their tick (half mode, two ticks a bit), so the instruction that samples always falls a quarter or
three quarters into a bit, whatever phase it started with."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("", "fuzz", "cores")] + [os.path.join(HERE, "..", "..", "sw")]

import codec  # noqa: E402

UNIT = 12                                   # clocks a bit: 5 Mbit/s. The byte-engine needs about 114 clocks for a symbol, so 8 as in serdes.py is too fast
T6, T4 = 128, 256                           # T6: 64 words for each disparity. T4: ten tables of 16

FIND = """
loop:   in   l0
        jmp  !reflex loop
        in   l0                             ; the comma's 7 bits are in; this is bit 8
        set  l1=1
        in   l0
        clr  reflex
        in   l0
        set  l1=0
        in   l0
        jmp  loop
"""
CUT = """
loop:   in   l0
        jmp  !pin l1 loop
        in   l0
        clr  rx
        in   l0
        nop
        in   l0
        jmp  loop
"""
SEND = """
.wrap_target
        out  l0 tsr side 0
        nop  side 1
.wrap
"""
DECODE = f"""
        li   r4, {T6}
        b    loop
loop:   waitev 0x01
        in   r1, 0x0D                       ; ten bits, the first one on top
        mov  r2, r1
        shri r1, 4
        add  r1, r4
        ld   r1, [r1]                       ; 6b: the low five bits, and which 4b table comes next
        andi r2, 15
        mov  r3, r1
        shri r3, 7
        add  r2, r3
        ld   r2, [r2]                       ; 4b: the high three bits, control, wrong, and which 6b table comes next
        mov  r4, r2
        shri r4, 10
        shli r4, 6
        andi r1, 31
        or   r1, r2
        out  r1, 0x4C
        b    loop
"""


def tables():
    """(T6 of 128 words, T4 of 160 words)"""
    def after(rd, bits):
        d = codec.disp(bits)
        return rd if d == 0 else 1 if d > 0 else -1

    def w(n, i):
        return f"{i:0{n}b}"
    kinds = "plain", "needs A7", "K28", "K with A7", "wrong"

    def at(kind, rd):
        return T4 + 16 * (2 * kinds.index(kind) + (rd > 0))
    six = []
    for rd in (-1, 1):
        for i in range(64):
            s = w(6, i)
            rd6, low, kind = after(rd, s), 0, "wrong"
            if s == ("001111" if rd < 0 else "110000"):
                low, kind = 28, "K28"
            for v, both in codec.SIX.items():
                if both[rd > 0] == s:
                    low = v
                    kind = "needs A7" if v in ((17, 18, 20) if rd6 < 0 else (11, 13, 14)) else "K with A7" if v in (23, 27, 29, 30) else "plain"
            six.append(low | at(kind, rd6) << 7)
    four = []
    for kind in kinds:
        for rd in (-1, 1):
            for i in range(16):
                s = w(4, i)
                high, k, wrong = 0, 0, 1
                for v, both in codec.FOUR.items():
                    if kind in ("plain", "K with A7", "needs A7") and both[rd > 0] == s and not (kind == "needs A7" and v == 7):
                        high, wrong = v, 0
                if kind in ("needs A7", "K with A7") and s == codec.A7[rd > 0]:
                    high, k, wrong = 7, int(kind == "K with A7"), 0
                if kind == "K28":
                    s28 = s if rd > 0 else "".join("10"[int(c)] for c in s)
                    if s28 in codec.K28:
                        high, k, wrong = codec.K28.index(s28), 1, 0
                four.append(high << 5 | k << 8 | wrong << 9 | (T6 + 64 * (after(rd, s) > 0)) >> 6 << 10)
    return six, four


class Ear:
    """The chip on a bench. play() puts levels on uio0, one for each clock; heard() gives (byte, control, wrong) for each symbol so far"""

    def __init__(self, unit=UNIT, find=FIND):
        import test_cores as cores
        from braavos.bitasm import assemble as basm
        from braavos.byteasm import assemble
        from lib.board import R
        self.b = b = cores.bench_chip()
        code, _ = assemble(DECODE)
        assert len(code) <= T6
        six, four = tables()
        b.write(R.SRAM_BASE, code)
        b.write(R.SRAM_BASE + T6, six + four)
        half = dict(div=unit // 2, frac=0, code=R.code_cfg(dpll=True), sscfg=R.SS_DPLL_HALF)
        b.setup_engine(0, basm(CUT), shift=R.shift_cfg(rx_bits=10, rx_lsb=False, autopull=False), lanein0=R.lane_in(R.uio(0), 9), **half)
        b.setup_engine(1, basm(find), shift=R.shift_cfg(rx_bits=0, rx_lsb=False, autopull=False, autopush=False),
                       lanein0=R.lane_in(R.uio(0)), lanecfg=R.lane_cfg({1: {"oe"}}), **half)
        b.setup_engine(2, basm(SEND), div=3, frac=0, shift=R.shift_cfg(tx_bits=10, tx_lsb=True, autopush=False),
                       lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}), sscfg=1)
        b.write(R.eng(1, 0x10), R.reflex(31, 0x7F, 0b0011111, 1) + R.reflex(31, 0x7F, 0b1100000, 1))
        b.write(R.eng(1, R.E_PC), 0)             # lanes rest low: uo1 must not look like a comma
        b.write(R.eng(2, R.E_PC), 0)
        for pin, e, lane in ((1, 1, 1), (2, 2, 0), (3, 2, 1)):
            b.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(e, lane))
        self.R, self.bits, self.last = R, [], 0
        b.every_clock.append(self._out)
        self.b.sim.uio_in = 0xFF
        b.write(R.glob(R.G_CTRL), 0x107)

    def _out(self, s):
        c = s.uo_out >> 3 & 1
        if c and not self.last:
            self.bits.append(s.uo_out >> 2 & 1)
        self.last = c

    def play(self, levels):
        s = self.b.sim
        for v in levels:
            s.uio_in = 0xFE | v
            self.b.clock()

    def heard(self):
        out = []
        for i in range(0, len(self.bits) - 9, 10):
            v = sum(b << k for k, b in enumerate(self.bits[i:i + 10]))
            out.append((v & 255, v >> 8 & 1, v >> 9))
        return out


def model(bits, count=0):
    """What the chip must send out for a string of bits, wrong symbols and all. `count`: bits of a word it had already when they begin."""
    ear, out, word, since = codec.Listener(), [], "1" * count, None
    tail = "1" * 7
    for c in bits:
        word, tail = word + c, (tail + c)[-7:]
        if len(word) == 10:
            out.append(ear.hear(word))
            word = ""
        if since is not None:
            since += 1
        if since == 3:                      # the symbol that began with the comma is over
            word, since = "", None
        if tail in ("0011111", "1100000"):
            since = 0
    return out


def agrees(bits, heard):
    """The chip's output against the model. A wrong symbol's byte may be anything. What the line engines had counted before the first bit is not known.
    On a line at rest there is no edge to follow, so the very first bit may be read twice or not at all; the comma repairs that, but the symbol after it can
    then be marked as wrong too."""
    for count, first in ((c, f) for f in (bits, bits[0] + bits, bits[1:]) for c in range(10)):
        want = model(first, count)
        for skip in range(2):               # words of the idle line before it
            got = heard[len(heard) - len(want) - skip:len(heard) - skip]
            if len(got) == len(want) and all(g[2] == w[2] and (w[2] or g[:2] == w[:2]) for g, w in zip(got, want)):
                return True
    return False


def line(bits, unit=UNIT, fast=0.0, phase=0.0, jitter=None):
    """Levels at each clock for a string of bits; `fast`: how much faster the sender's clock runs; `jitter()`: clocks that each edge is moved"""
    out, step, n = [], unit / (1 + fast), 0
    for i, c in enumerate(bits):
        end = phase + (i + 1) * step
        if jitter and i + 1 < len(bits) and bits[i + 1] != c:
            end += jitter()
        while n < end:
            out.append(int(c))
            n += 1
    return out


def stream(r, n, every=16):
    """n symbols as a string of bits: a comma every so often, a few other control symbols (not K28.7, which can look like a comma in the wrong place), data"""
    rd, bits = -1, ""
    for i in range(n):
        if i % every == 0:
            s, rd = codec.enc_k(r.choice((0xBC, 0x3C)), rd)
        elif r.random() < .05:
            s, rd = codec.enc_k(r.choice([k for k in codec.CONTROL if k != 0xFC]), rd)
        else:
            s, rd = codec.enc_byte(r.randrange(256), rd)
        bits += s
    return bits


def damage(bits, how, r, lo=170):
    """One bit lost, one added, or five turned over, somewhere after the first `lo` bits"""
    k = r.randrange(lo, len(bits) - 200)
    if how == "lost":
        return bits[:k] + bits[k + 1:]
    if how == "added":
        return bits[:k] + r.choice("01") + bits[k:]
    b = list(bits)
    for k in r.sample(range(lo, len(bits)), 5):
        b[k] = "10"[int(b[k])]
    return "".join(b)


def right(bits, r, find=FIND, **k):
    """Does a fresh chip that hears these bits, from any phase, send out exactly what the model does?"""
    e = Ear(find=find)
    e.b.clock(40 * UNIT)
    e.play(line(bits, phase=r.random() * UNIT, **k))
    e.b.clock(230)
    return agrees(bits, e.heard())


if __name__ == "__main__":
    import random
    what, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    if what == "model":                     # what a lost or added bit costs, on the model, with a comma every 16 symbols
        n = flagged = silent = 0
        after = {0: 0, 1: 0}                # wrong after the next comma: without a flag, with one
        for i in range(lo, hi):
            r = random.Random(f"cost{i}")
            clean = stream(r, 80)
            good, got = model(clean), model(damage(clean, r.choice(("lost", "added")), r))
            first = next(k for k, (a, b) in enumerate(zip(good, got)) if a != b)
            comma = (first // 16 + 1) * 16
            before = got[first:comma + len(got) - len(good)]
            n, flagged, silent = n + 1, flagged + sum(x[2] for x in before), silent + sum(not x[2] for x in before)
            for k in range(1, len(good) - comma):               # counted from the end; the comma itself is spent on finding the place
                if good[-k] != got[-k]:
                    after[got[-k][2]] += 1
        print(n, "accidents. Up to the next comma:", flagged, "symbols flagged,", silent, "wrong without a flag. After it:", after[1], "right ones flagged,", after[0], "wrong without a flag")
    else:
        good = 0
        for i in range(lo, hi):
            r = random.Random(f"{what}{i}")
            bits, k = stream(r, 60), {}
            if what in ("lost", "added", "flipped"):
                bits = damage(bits, what, r)
            elif what.startswith("speed"):
                k["fast"] = float(what[5:]) / 100
            elif what.startswith("jitter"):
                k["jitter"] = lambda: r.uniform(-1, 1) * float(what[6:])
            good += right(bits, r, **k)
        print(what, good, "of", hi - lo)
