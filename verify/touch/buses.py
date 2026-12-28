"""Buses to listen to: made-up ones with their electrical times, and recordings of real ones. And the counting of touch.py in plain Python."""

import math
import os
import re
import zipfile
from collections import defaultdict

from lib.board import CLOCK_NS


class Bus:
    """An I2C controller and its devices as edges [(ns, scl, sda)]. Times in ns.

    A device pulls the data line `delay` after the clock's fall and lets go as late. A line that is let go is high after `rise`. The controller
    has its own clock with jitter, and moves its data `hold` after the clock's fall."""

    def __init__(self, rng, rise=250.0, khz=400.0, hold=100.0, jitter=1.0, clock_ppm=0.0):
        self.rng, self.rise, self.hold, self.jitter = rng, rise, hold, jitter
        period = 1e6 / khz * (1 + clock_ppm * 1e-6)
        self.high = period * .3 if khz > 100 else period * .45
        self.low = period - self.high
        self.t, self.edges, self.free = 1000.0, [(0.0, 1, 1)], -1e9         # `free`: when the data line was let go last
        self.scl = self.sda = 1

    def put(self, t, scl=None, sda=None):
        self.scl, self.sda = self.scl if scl is None else scl, self.sda if sda is None else sda
        self.edges.append((t, self.scl, self.sda))

    def wait(self, ns):
        self.t += ns + self.rng.gauss(0, self.jitter)

    def bit(self, v, after):
        """The clock is low since self.t. The line gets the level v, whoever moves it does so `after` the fall."""
        t = self.t + after
        if v and not self.sda:
            self.put(t + self.rise, sda=1)
        elif not v and self.sda:
            self.put(t, sda=0)
        self.wait(self.low)
        self.put(self.t, scl=1)
        self.wait(self.high)
        self.put(self.t, scl=0)

    def hand_over(self, v, old, new):
        """A bit after which somebody else has the line: one lets go, the other pulls if the bit is 0. If that comes late, the line is high meanwhile."""
        if not v and not self.sda and new > old + self.rise:
            self.put(self.t + old + self.rise, sda=1)
        self.bit(v, old if v else new)

    def begin(self):
        if not self.scl:
            self.bit_high()
        self.wait(self.high)
        self.put(self.t, sda=0)
        self.wait(self.high)
        self.put(self.t, scl=0)

    def bit_high(self):
        if not self.sda:
            self.put(self.t + self.hold + self.rise, sda=1)
        self.wait(self.low)
        self.put(self.t, scl=1)

    def end(self):
        if self.sda:
            self.put(self.t + self.hold, sda=0)
        self.wait(self.low)
        self.put(self.t, scl=1)
        self.wait(self.high)
        self.put(self.t + self.rise, sda=1)
        self.wait(self.low + self.rise)

    def byte(self, v, sender, answer, first):
        """`sender`, `answer`: delay of who sends and of who acknowledges, None for nobody. `first`: who had the line before."""
        self.hand_over(v >> 7, first, sender)
        for i in range(6, -1, -1):
            self.bit(v >> i & 1, sender)
        self.hand_over(int(answer is None), sender, answer)

    def message(self, address, data, delay, read):
        """delay: of the device, None if nobody has this address"""
        self.begin()
        self.byte(address << 1 | read, self.hold, delay, 0)
        if delay is not None:
            last = delay
            for n, v in enumerate(data):
                if read:
                    self.byte(v, delay, None if n == len(data) - 1 else self.hold, last)
                    last = self.hold
                else:
                    self.byte(v, self.hold, delay, last)
                    last = delay
        self.end()


def rising(ohm, pf, threshold=.55):
    """ns until a wire with this pull-up and load has risen to the input's threshold"""
    return ohm * pf * 1e-3 * -math.log(1 - threshold)


def recording(path, seconds=None):
    """The edges [(ns, scl, sda)] of a sigrok session"""
    z = zipfile.ZipFile(path)
    meta = z.read("metadata").decode()
    number, unit = re.search(r"samplerate=\s*([\d.]+)\s*(\w*)", meta).groups()
    rate = float(number) * {"": 1, "Hz": 1, "kHz": 1e3, "MHz": 1e6}[unit]
    probes = {name.strip().lower(): int(n) - 1 for n, name in re.findall(r"probe(\d+)=(.*)", meta)}
    scl, sda = probes["scl"], probes["sda"]
    assert re.search(r"unitsize=(\d+)", meta)[1] == "1"
    parts = sorted((n for n in z.namelist() if n.startswith("logic-1")), key=lambda n: int(n.split("-")[2]) if n.count("-") > 1 else 0)
    data = b"".join(z.read(n) for n in parts).translate(bytes((v >> scl & 1) * 2 | v >> sda & 1 for v in range(256)))
    if seconds:
        data = data[:int(seconds * rate)]
    return [(m.start() / rate * 1e9, m[0][0] >> 1, m[0][0] & 1) for m in re.finditer(rb"(.)\1*", data, re.S)]


def play(b, edges, phase=0.0, speed=1.0):
    """Puts the edges on the chip's pins, idle time shortened"""
    for level, clocks in levels(edges, phase, speed):
        b.sim.uio_in = 0xFC | (level & 1) << 1 | level >> 1
        b.clock(clocks)
    b.clock(400)


def levels(edges, phase=0.0, speed=1.0, idle=1200):
    """[(scl * 2 + sda, clocks)] as the chip's clock sees them"""
    out, at = [], 0
    for (t, c, d), (t2, _, _) in zip(edges, edges[1:] + [(edges[-1][0] + 1e4, 1, 1)]):
        until = max(at, math.ceil((t2 / speed + phase) / CLOCK_NS))
        if until > at:
            out.append((c << 1 | d, min(until - at, idle)))
        at = until
    return out


class Count:
    """What the three programs do, on the levels of `levels`. Gives the same news and the same records as the chip."""

    def __init__(self, most=36, limit=40, slow=1):
        self.most, self.limit, self.slow = most, limit, slow
        self.sums, self.known, self.news, self.off = defaultdict(int), {}, [], defaultdict(list)
        self.seen = set()

    def take(self, address, letgo, count):
        if not 0 < count < self.most:
            return
        k = address, letgo
        s = self.sums[k] + (count << 5) + 1
        if s & 31:
            self.sums[k] = s
            return
        self.sums[k] = 0
        v = s >> 5
        if k not in self.known:
            self.known[k] = v
            return
        off = v - self.known[k]
        self.off[k].append(off)
        self.known[k] += (off > 0) - (off < 0)
        if abs(off) >= self.limit:
            self.news.append((address, "letgo" if letgo else "pull"))

    def play(self, runs, late=1):
        """`late`: clocks from the first sample of a low clock line to the first look at the data line"""
        at, was, live, who = 0, 3, False, None
        starts = []
        for level, n in runs:
            starts.append((at, level, n))
            at += n
        bits, count, letgo = [], None, None
        for i, (t, level, n) in enumerate(starts):
            c, d, wc, wd = level >> 1, level & 1, was >> 1, was & 1
            was = level
            if c and wc and d != wd:
                live, bits, who, first = not d, [], None, True
                continue
            if not live:
                continue
            if c and not wc:
                bits.append(d)
                if len(bits) == 9:
                    if first:
                        first = False
                        if not d:
                            who = int("".join(map(str, bits[:7])), 2)
                            read = bits[7]
                            if who not in self.seen:
                                self.seen.add(who)
                                self.news.append((who, "new"))
                            self.take(who, False, count)
                    elif who is not None:
                        self.take(who, True, letgo)
                        if read:
                            who = 0                     # now the controller acknowledges
                        self.take(who, False, count)
                    bits = []
            if wc and not c and (len(bits) == 8 or not bits and not first):
                want = 1 if not bits else 0
                r = self.until(starts, i, t + late + want, want)          # Y is loaded in between
                if want:
                    letgo = r
                else:
                    count = r
        return self

    def until(self, runs, i, t, want):
        """How often the two instructions go round until the data line is `want`"""
        k = 0
        while True:
            while i < len(runs) and runs[i][0] + runs[i][2] <= t:
                i += 1
            if i == len(runs) or runs[i][1] & 1 == want:
                return k
            k += 1
            t += 2 * self.slow
            if k == self.most:
                return k


def count(runs, late=1, **kw):
    return Count(**kw).play(runs, late)


SIGROK = os.environ.get("SIGROK_DUMPS", "sigrok-dumps")
