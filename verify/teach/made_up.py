"""Made-up wire protocols: a line code with random timing, word size, polarity and length. Nothing here knows about any chip.

A message is the list of its bits in the order on the wire. `wave` says what a device puts on the wires, `judge` whether a sender got it right.
Eight families: `async` start and stop bit, `nrz` a start bit and then no edge guaranteed for up to seven bits, `manch` Manchester, `pwm` and `ppm`
the length of a pulse or of the gap after it, `sync` a clock beside the data, `sync2` the same with two data wires, `reply` as `async`, and the other
end has to answer. Times are in ns. `dir`: "rx" the device talks, "tx" it listens, "both" for `reply`."""

import math
import random

FAMILIES = "async", "nrz", "manch", "pwm", "ppm", "sync", "sync2", "reply"


class Protocol:
    def __init__(self, seed, i, shortest=(40, 4000)):
        r = random.Random(f"{seed}/{i}")
        self.name, self.family = f"{seed}/{i}", FAMILIES[i % 8]
        self.dir = "both" if self.family == "reply" else ("rx", "tx")[i // 8 % 2]
        self.pulse = f = math.exp(r.uniform(*map(math.log, shortest)))          # the shortest pulse
        self.idle = r.getrandbits(1)
        self.active = 1 - self.idle
        self.width, self.count = r.randint(5, 16), r.randint(1, 4)              # bits in a word, words in a message
        self.jitter = r.uniform(0, 0.05) * f
        self.off = r.uniform(-1.5, 1.5) * (2 if self.family in ("pwm", "ppm") else 1) / 100
        self.period = f
        if self.family in ("async", "reply"):
            self.width = r.randint(5, 13)
        if self.family == "reply":
            self.count = 1
        if self.family == "nrz":
            self.run = r.randint(3, 7)
        if self.family == "manch":
            self.width, self.count = r.choice([(w, m) for w in range(5, 17) for m in range(1, 5) if w * m <= 32])
            self.period, self.polarity = 2 * f, r.getrandbits(1)
        if self.family == "pwm":
            high, low, self.long1 = f * r.uniform(1.6, 4), f * r.uniform(1, 3), r.getrandbits(1)
            self.zero, self.one = (f, high) if self.long1 else (high, f)
            self.period = high + low
        if self.family == "ppm":
            self.mark, gap, self.long1 = f * r.uniform(1, 2), f * r.uniform(1, 2), r.getrandbits(1)
            wide = gap + max(1.5 * f, gap * r.uniform(0.8, 2))
            self.zero, self.one = (gap, wide) if self.long1 else (wide, gap)
        if self.family in ("sync", "sync2"):
            self.period, self.take = 2 * f, r.getrandbits(1)                    # data counts at the clock's rising (1) or falling (0) edge
            self.first = (self.take == 1) == (self.idle == 0)                   # which is the first edge of a clock pulse?
            self.delay = r.uniform(0, 0.15) * f
            if self.family == "sync2" and self.width * self.count % 2:
                self.width += 1 if self.width < 16 else -1
        self.size = self.width * self.count

    @property
    def lanes(self):
        """How many wires"""
        return {"sync": 2, "sync2": 3}.get(self.family, 1)

    @property
    def rest(self):
        """Levels of data, clock and second data wire when nothing happens"""
        return (0, self.idle, 0) if self.lanes > 1 else (self.idle, 0, 0)

    def message(self, r):
        bits = [r.getrandbits(1) for _ in range(self.size)]
        if self.family == "manch":
            bits[0] = 1                                                         # known to both, so that the first edge says where a bit begins
        if self.family == "nrz":
            run, last = 1, self.active
            for j, b in enumerate(bits):
                if b == last and run == self.run:
                    b = 1 - b
                run, last = run + 1 if b == last else 1, b
                bits[j] = b
        return bits

    def frames(self, bits):
        w = self.width
        return [[self.active] + bits[j:j + w] + [self.idle] for j in range(0, len(bits), w)]

    def halves(self, bits):
        return [h for b in bits for h in (1 - (b ^ self.polarity), b ^ self.polarity)]

    def steps(self, levels, unit, t=0.0):
        """Edges of a wire that has these levels one after another"""
        out, last = [], self.idle
        for v in levels:
            if v != last:
                out.append((t, v))
                last = v
            t += unit
        return out + ([(t, self.idle)] if last != self.idle else [])

    def edges(self, bits):
        """Edges of the data wire of a perfect sender, for the families with one wire and no frames"""
        if self.family == "nrz":
            return self.steps([self.active] + bits, self.period)
        if self.family == "manch":
            return self.steps(self.halves(bits), self.pulse)
        out, t = [], 0
        if self.family == "pwm":
            for b in bits:
                out += [(t, self.active), (t + (self.one if b else self.zero), self.idle)]
                t += self.period
            return out
        for b in bits:
            out += [(t, self.active), (t + self.mark, self.idle)]
            t += self.mark + (self.one if b else self.zero)
        return out + [(t, self.active), (t + self.mark, self.idle)]

    def wave(self, bits, r):
        """What a real device does, slightly off and shaky: [(ns, (data, clock, second data))]"""
        def real(t):
            return t / (1 + self.off) + r.uniform(-self.jitter, self.jitter)

        if self.lanes == 1:
            if self.family in ("async", "reply"):
                out, t = [], 0.0
                for f in self.frames(bits):
                    out += self.steps(f, self.period, t)
                    t += (len(f) + r.uniform(0, 3)) * self.period
            else:
                out = self.edges(bits)
            return [(real(t), (v, 0, 0)) for t, v in out]
        events, w, t, half = [], self.lanes - 1, 0.0, self.pulse
        for j in range(0, len(bits), w):
            data = "data", (bits[j], bits[j + w - 1] if w == 2 else 0)
            shift = 0 if self.first else half
            events += [(t + shift + self.delay, *data), (t + half, "clock", self.active), (t + 2 * half, "clock", self.idle)]
            t += self.period
        d, c, out = (0, 0), self.idle, []
        for t, what, v in sorted(events, key=lambda e: e[0]):
            d, c = (v, c) if what == "data" else (d, v)
            out.append((real(t), (d[0], c, d[1])))
        return out

    # -------------------------------------------------------------------------------------------------- a sender is judged
    def fits(self, got, ideal, tail=None):
        """None if all edges are where they belong, give or take a fifth of the shortest pulse, for a sender at most 1.5 % off"""
        tol = 0.2 * self.pulse
        if len(got) != len(ideal):
            return f"{len(got)} edges, want {len(ideal)}"
        if [v for _, v in got] != [v for _, v in ideal]:
            return "levels"
        for off in range(-15, 16):
            far = [(g - got[0][0]) - t * (1 + off / 1000) for (g, _), (t, _) in zip(got, ideal)]
            if max(far) - min(far) <= 2 * tol:
                return None
        return "timing"

    def judge(self, bits, data, clock, second):
        """What is wrong with a message, or None. The wires come as [(ns, level)], without the level at the start
        except for data wires beside a clock"""
        if self.family in ("async", "reply"):
            before = None
            for f in self.frames(bits):
                ideal = self.steps(f, self.period)
                bad = self.fits(data[:len(ideal)], ideal)
                if bad:
                    return bad
                if before is not None and data[0][0] - before < (self.width + 2) * self.period * 0.985 - 0.4 * self.pulse:
                    return "stop bit short"
                before, data = data[0][0], data[len(ideal):]
            return "extra edges" if data else None
        if self.lanes == 1:
            return self.fits(data, self.edges(bits))
        taken, w = [t for t, v in clock if v == self.take], self.lanes - 1
        if len(taken) != len(bits) // w:
            return f"{len(taken)} clocks, want {len(bits) // w}"
        gaps = [b - a for a, b in zip(taken, taken[1:])]
        if gaps and (min(gaps) < self.period * 0.985 - 1 or sum(gaps) / len(gaps) > self.period * 1.4):
            return "clock period"
        if any(b[0] - a[0] < 0.6 * self.pulse for a, b in zip(clock, clock[1:])):
            return "clock pulse short"
        for i, t in enumerate(taken):
            for lane, wire in enumerate((data, second)[:w]):
                for x in (-0.4, 0, 0.4):
                    if [v for s, v in wire if s <= t + x * self.pulse][-1:] != [bits[i * w + lane]]:
                        return f"data at clock {i}"
        return None
