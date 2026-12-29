"""What a device has to say about itself: the program that plays the other end of a made-up protocol, packed as a lesson.

`Lesson(protocol)` is the work of the device's maker, done once and kept in the device as a constant. Whole
patterns of ticks are tried until the edges lie best. The pins change and are read on half clocks (HALF_OUT, HALF_IN in docs/registers.md)."""

import itertools
import math
import random

from teach import MAGIC, R, UNIT
from lib.board import CLOCK_NS as CLOCK
from braavos.bitasm import AsmError, assemble

HALF_OUT = 1 << 8
PHASES = 0.02, 0.25, 0.48, 0.52, 0.75, 0.98             # of a clock: how long before a clock edge the wire changed

def change(u, k):
    """Clocks from a start to the moment when a pin changes in tick k: whole ones, and a half if the tick's fraction is that much"""
    a = (k - 1) * round(u * 256)
    return 1 + (a >> 8) + 0.5 * (a & 255 >= 128)


def rest(n):
    """nops for n ticks"""
    return [f"nop [{min(8, n - i) - 1}]" for i in range(0, n, 8)]


def hold(op, n):
    k = min(n, 8)
    return [f"{op} [{k - 1}]"] + rest(n - k)


def error(steps, ideal, u):
    """Half of how far the edges are spread around those of the best sender within 1.4 %, in ns"""
    k, t, first = 1, 0.0, change(u, 1)
    at = [(0.0, 0.0)]
    for s, i in zip(steps, ideal):
        k, t = k + s, t + i
        at.append(((change(u, k) - first) * CLOCK, t))
    best = 1e9
    for off in range(-14, 15, 2):
        d = [a - b * (1 + off / 1000) for a, b in at]
        best = min(best, (max(d) - min(d)) / 2)
    return best


def pattern(period, marks, least, symbol, n):
    """Ticks per clock and lengths of the pieces of a bit, for marks at these ns. `symbol(bit, pieces)`: (ticks, ns) between its edges"""
    r, best = random.Random(5), None
    bits = [r.getrandbits(1) for _ in range(n)]
    for whole in range(sum(least), 49):
        near = [round(m / period * whole) for m in marks]
        exact = period / whole / CLOCK
        for shift in itertools.product((-1, 0, 1), repeat=len(marks)):
            at = [0] + [a + b for a, b in zip(near, shift)] + [whole]
            pieces = [b - a for a, b in zip(at, at[1:])]
            if any(a < b for a, b in zip(pieces, least)):
                continue
            for u in {exact, float(int(exact)), float(int(exact) + 1)}:
                if u < 1 or abs(u / exact - 1) > 0.08:
                    continue
                parts = [symbol(b, pieces) for b in bits]
                e = error([x for a, _ in parts for x in a], [x for _, a in parts for x in a], u)
                if best is None or e < best[0] - 0.01:
                    best = e, u, pieces
    if best is None:
        raise ValueError("no tick setting in range")
    return best[1:]


def restart(q, late):
    """What the divider holds after an edge that asks for q / 256 clocks: half a clock less if the wire had changed in the first half of the clock"""
    return q + (256 if late else 128)


def sample(a):
    """When the wire is read, in clocks after the restart: the clock before the tick, and half a clock later if the fraction says so"""
    return (a >> 8) - 1 + 0.5 * (a & 255 >= 128)


def centre(period, width):
    """(tick, way) whose samples stay nearest the middle of the bits for a sender up to 1.5 % off. Way 0: two ticks a bit. Way 1: one, and the edge
    restarts it with a half"""
    c, best = period / CLOCK, (99, max(1, period / CLOCK / 2), 0)
    for way in (0, 1) if c <= 12 else (0,):
        t = c if way else c / 2
        for q in range(max(256, int(t * 256 * 0.93)), int(t * 256 * 1.05) + 2, 1 if c < 8 else 2 if c < 60 else 8):
            worst = 0
            for phase in PHASES:
                a = restart(q >> way, phase <= 0.5)
                for i in {0, width // 2, width - 1}:
                    at = phase + sample(a + q * (1 + i if way else 2 + 2 * i))
                    worst = max(worst, *(abs(at - (1.5 + i) * c * k) for k in (0.985, 1.015)))
            if worst < best[0] - (0.02 if way != best[2] else 0):
                best = worst, q / 256, way
    return best[1:]


def between(low, high, after):
    """Tick for one sample behind an edge: later than `low`, before `high`, and the program is ready for an edge at `after` (all in ns)"""
    low, high, after = (x / CLOCK for x in (low, high, after))
    best = None
    for q in range(256, int(high * 256) + 257, 32):
        room = 1e9
        for phase in PHASES:
            a = restart(q, phase <= 0.5)
            at = phase + sample(a)
            room = min(room, at - low, high - at, after - phase - (a >> 8))
        if best is None or room > best[0]:
            best = room, q / 256
    return best[1]


def follow(p):
    """Tick of one shortest pulse for clock recovery in half mode, tried on a small model of the divider"""
    u = p.pulse / CLOCK
    if u > 9:
        return u
    r, tries = random.Random(1), []
    for j in range(60):
        k = u * (1 + (j % 5 - 2) / 2 * 0.015)
        bits = (p.message(r) + p.message(r))[:33 if p.family == "manch" else 66]
        if p.family == "nrz":
            for i in range(p.run + 1, len(bits)):
                if len(set(bits[i - p.run:i + 1])) == 1:
                    bits[i] ^= 1
        levels = p.halves(bits) if p.family == "manch" else [p.active] + bits
        if levels[0] == p.idle:
            levels = levels[1:]
        begin = 1 + r.random()
        edges = [math.ceil(2 * (begin + (i + r.uniform(-1, 1) * 0.05) * k)) for i in range(len(levels)) if i == 0 or levels[i] != levels[i - 1]]
        line, now = [], p.idle
        for c in range(2 * int(begin + len(levels) * k)):       # half clocks
            while edges and edges[0] <= c:
                now ^= 1
                edges.pop(0)
            line.append(now)
        tries.append((levels, line))
    best = None
    near = sorted(range(max(256, int(u * 0.85 * 256)), int(u * 1.2 * 256), 16 if u > 3 else 8), key=lambda q: abs(q - u * 256))
    for q in near + [256 * x for x in (int(u), int(u) + 1) if x]:
        wrong = 0
        for levels, line in tries:
            count, part, last, got = None, 0, p.idle, []
            for half, v in zip(line[1::2], line[2::2]):
                edge, was, last = v != last, last, v
                if count is None:
                    if edge:
                        count, part = divmod(restart(q >> 1, half != v), 256)
                    continue
                tick = count <= 1
                if tick:
                    got.append(half if part & 128 else was)
                if edge:
                    count, part = divmod(restart(q >> 1, half != v) + (q if tick and half == v and part & 128 else 0), 256)
                elif tick:
                    count, part = divmod(part + q, 256)
                else:
                    count -= 1
            m = min(len(got), len(levels) - 2)
            wrong += got[:m] != levels[:m] or m < len(levels) - 2
            if best and wrong >= best[0]:
                break
        if best is None or wrong < best[0]:
            best = wrong, q / 256
        if not wrong:
            break
    return best[1]


def words(bits, width):
    return [sum(b << i for i, b in enumerate(bits[j:j + width])) for j in range(0, len(bits), width)]


class Lesson:
    """`send(bits)`: the words that a host has to hand over for a message, `got(words)`: the bits that they mean"""

    def __init__(self, p):
        self.p, self.width, self.flip = p, p.width, 0
        self.talk = self.listen = 0             # words after which engine 1 is started, or started again
        self.ends = False                       # does the program halt by itself?
        self.code, self.side = {}, 0
        self.halves = p.dir != "tx" and p.lanes == 1        # an edge restarts the tick, and the wire is read, to half a clock
        self.see, self.drive = (0, 1, 2, 3), {}
        self.lines, self.tick = getattr(self, p.dir + "_" + p.family)()
        if self.tick < 1:
            raise ValueError("a tick shorter than a clock")
        self.words = self.pack()

    # ------------------------------------------------------------------------------------------- the device talks
    def rx_async(self):
        p = self.p
        u, way = centre(p.period, p.width)
        self.side = R.SS_DPLL_HALF * way
        return [".wrap_target", f"wait {self.edge} l0 resync", "nop", *self.take(way), ".wrap"], u

    def take(self, way):
        return ["in l0"] * self.p.width if way else [f"ld x {self.p.width - 1}", "b: in l0", "jmp x-- b"]

    @property
    def edge(self):
        return "rise" if self.p.active else "fall"

    def rx_nrz(self):
        self.code, self.side, self.listen = dict(dpll=True), R.SS_DPLL_HALF, self.p.count
        return [f"wait {self.edge} l0 resync", "nop", ".wrap_target", "in l0", ".wrap"], follow(self.p)

    def rx_manch(self):
        p, self.code, self.side, self.flip = self.p, dict(dpll=True), R.SS_DPLL_HALF, self.p.polarity
        late = [] if p.halves([1])[0] == p.idle else ["nop"]
        return [".wrap_target", f"ld x {p.size - 1}", f"wait {self.edge} l0 resync", *late, "b: in l0", "jmp x-- b", ".wrap"], follow(p)

    def rx_pwm(self):
        p = self.p
        self.flip = 1 - (p.long1 ^ p.idle)
        return [".wrap_target", f"wait {self.edge} l0 resync", "in l0", ".wrap"], between(*sorted((p.zero, p.one)), p.period)

    def rx_ppm(self):
        p = self.p
        short, long = sorted((p.zero, p.one))
        self.flip = int(p.long1 != p.idle)
        look, edge = (short + min(long - short, p.mark) / 2) / CLOCK - 0.5, f"wait {'rise' if p.idle else 'fall'} l0"
        if look < 12:                           # no time to count, but then the last mark is over before the chip begins anew
            self.listen = p.count
            return [".wrap_target", f"{edge} resync", "in l0", ".wrap"], between(short, min(long, short + p.mark), short + p.mark)
        # short ticks: two of them have to fit between the sample and the end of the next mark
        return [".wrap_target", f"ld x {p.size - 1}", f"b: {edge} resync", "nop [7]", "nop", "in l0", "jmp x-- b", edge, ".wrap"], look / 10

    def rx_sync(self):
        two = ["in l2"] if self.p.lanes == 3 else []
        return [".wrap_target", f"wait {'rise' if self.p.take else 'fall'} l1", "in l0", *two, ".wrap"], 1

    rx_sync2 = rx_sync

    # ------------------------------------------------------------------------------------------- the device listens
    def tx_async(self):
        p, self.width, self.talk, self.drive = self.p, self.p.width + 2, self.p.count, {1: 0}
        return [f"set l0={p.idle} [7]", "nop [7]", ".wrap_target", "out l0 tsr", ".wrap"], p.period / CLOCK

    def tx_manch(self):
        self.width, self.drive = 16, {1: 0}
        self.talk = math.ceil((2 * self.p.size + 1) / 16)      # with a level of rest behind it
        return [f"set l0={self.p.idle} [7]", "nop [7]", ".wrap_target", "out l0 tsr", ".wrap"], self.p.pulse / CLOCK

    def tx_nrz(self):
        p, self.width, self.drive, u = self.p, 16, {1: 0}, self.p.period / CLOCK
        self.talk = math.ceil((p.size + 2 * (u < 2)) / 16)
        if u < 2:
            return [f"set l0={p.idle} [7]", "nop [7]", ".wrap_target", "out l0 tsr", ".wrap"], u
        self.ends = True                        # the program makes the start bit, so 64 bits fit into the queue
        return [f"set l0={p.idle} [7]", f"ld x {p.size - 1}", f"set l0={p.active} [1]", "k: out l0 tsr", "jmp x-- k", f"set l0={p.idle}", "halt"], u / 2

    def tx_pwm(self):
        p, self.drive, self.ends, self.talk = self.p, {1: 0}, True, self.p.count
        a, b = sorted((p.zero, p.one))
        u, (x, y, z) = pattern(p.period, [a, b], [1, 1, 2],
                               lambda v, q: ((q[0] + q[1], q[2]), (b, p.period - b)) if v else ((q[0], q[1] + q[2]), (a, p.period - a)), p.size)
        self.flip = 1 - (p.long1 ^ p.idle)
        return [f"set l0={p.idle} [7]", f"ld x {p.size - 1}", "k:", *hold(f"set l0={p.active}", x), *hold("out l0 tsr", y),
                *hold(f"set l0={p.idle}", z - 1), "jmp x-- k", "halt"], u

    def tx_ppm(self):
        p, self.drive, self.ends, self.talk, self.see = self.p, {1: 0, "own": 1}, True, self.p.count, (0, 1, 4, 3)
        a, b = sorted((p.zero, p.one))
        u, (m, x, y) = pattern(p.mark + b, [p.mark, p.mark + a], [2, 3, 1],
                               lambda v, q: ((q[0], q[1] + q[2]), (p.mark, b)) if v else ((q[0], q[1]), (p.mark, a)), p.size)
        self.flip = 1 - p.long1
        return [f"set l0={p.idle} [7]", f"ld x {p.size - 1}", "k:", f"set l0={p.active}", *hold("out l1 tsr", m - 1), *hold(f"set l0={p.idle}", x - 2),
                "jmp !pin l2 q", *rest(y), "q: jmp x-- k", *hold(f"set l0={p.active}", m), f"set l0={p.idle}", "halt"], u

    def tx_sync(self):
        p, two, self.side = self.p, self.p.lanes == 3, 1
        self.drive, self.ends, self.talk = {1: 0, 2: 1, 3: 2}, True, p.count
        choice = [(u * 2 * h, -u, h) for h in range(2 if two or not p.first else 1, 7) for u in range(1, 300)
                  if p.period <= u * 2 * h * CLOCK <= 1.38 * p.period and (not two or (h - 1) * u * CLOCK >= 0.45 * p.pulse)]
        if not choice:
            raise ValueError("no clock setting in range")
        _, u, h = min(choice)
        clocks = p.size // (2 if two else 1)
        second = [f"out l2 tsr [{h - 2}]"] if two else []
        if p.first and h == 1:                  # as fast as it goes: no room for a count, the queue runs dry instead
            self.ends = False
            return [f"set l0=0 l1={p.idle} [7]", ".wrap_target", f"out l0 tsr side {p.idle}", f"nop side {p.active}", ".wrap"], -u
        lead = [f"set l0=0 l1={p.idle} [7]", f"ld x {clocks - 1}"]
        if p.first:
            return [*lead, f"k: out l0 tsr side {p.idle} [{0 if two else h - 1}]", *second, f"nop side {p.active} [{h - 2}]", "jmp x-- k",
                    f"set l1={p.idle}", "halt"], -u
        return [*lead, f"k: out l0 tsr side {p.active} [{0 if two else h - 1}]", *second, f"nop side {p.idle} [{h - 2}]", "jmp x-- k", "halt"], -u

    tx_sync2 = tx_sync

    # ------------------------------------------------------------------------------------------- both talk
    def both_reply(self):
        p, self.talk, self.ends, self.drive = self.p, 1, True, {1: 0}
        u, way = centre(p.period, p.width)
        self.side = R.SS_DPLL_HALF * way
        out = ["nop [2]", *["out l0 tsr"] * (p.width + 2)] if way else ["nop [5]", f"ld x {p.width + 1}", "r: out l0 tsr", "jmp x-- r"]
        return [f"set l0={p.idle}", f"wait {self.edge} l0 resync", "nop", *self.take(way), *out, "halt"], u

    # ------------------------------------------------------------------------------------------- packing
    def send(self, bits):
        p = self.p
        if p.family in ("async", "reply"):
            bits = [b for f in p.frames(bits) for b in f]
            return words(bits, p.width + 2)
        if p.family == "manch":
            bits = p.halves(bits) + [p.idle]
        if p.family == "nrz" and not self.ends:
            bits = [p.active] + bits + [p.idle]
        bits = [b ^ self.flip for b in bits]
        return words(bits + [p.idle] * (-len(bits) % self.width), self.width)

    def got(self, ws):
        return [(w >> i & 1) ^ self.flip for w in ws for i in range(self.p.width)]

    def pack(self):
        try:
            p, prog, f = self.p, assemble("\n".join(self.lines)), round(self.tick * 256)
        except AsmError as e:                   # more than 32 words: counts as a protocol without a program
            raise ValueError(e)
        sends = p.dir != "rx"
        shift = R.shift_cfg(tx_bits=(p.width + 2 if p.family == "reply" else self.width), rx_bits=p.width, autopull=sends, autopush=p.dir != "tx")
        lanes = R.lane_cfg({i: {"oe"} for i in range(3)}) if sends else 0
        levels = 15 if not sends else p.rest[0] | p.rest[1] << 1 | 8 if p.lanes > 1 else p.idle | 14
        seen = sum(w << 4 * i for i, w in enumerate(self.see))
        drive = sum((4 | lane) << 4 * (3 if w == "own" else w - 1) for w, lane in self.drive.items())
        return seal([MAGIC << 8 | len(prog.words), prog.wrap_target << 8 | prog.wrap, f >> 8, f & 255 | HALF_OUT * sends | R.FRAC_HALF_IN * self.halves, shift, R.code_cfg(**self.code), lanes,
                     levels | self.side << 4 | self.talk << 8 | self.ends << 11 | self.listen << 12, seen, drive] + prog.words)


def seal(ws):
    """The same words with the checksum behind them"""
    # CRC-32 as Ethernet has it, but highest bit first and not turned over at the end
    c = 0xFFFFFFFF
    for w in ws:
        for i in range(15, -1, -1):
            c = (c << 1 & 0xFFFFFFFF) ^ (0x04C11DB7 if (c >> 31) ^ (w >> i & 1) else 0)
    return ws + [c >> 16, c & 0xFFFF]


def pulses(ws, unit=UNIT * CLOCK):
    """The lesson on its wire: [(ns, level)], and when the wire is free. It begins with a low that ends whatever was there before, and there is another
    low behind it, for if the wire rose at once then the chip would take that for the next mark"""
    out, t = [(0.0, 0)], 6 * unit
    out += [(t, 1), (t + 4 * unit, 0)]
    t += 6 * unit
    for w in ws:
        for i in range(15, -1, -1):
            out += [(t, 1), (t + (2 if w >> i & 1 else 1) * unit, 0)]
            t += 3 * unit
    return out, t + 30 * unit
