"""The test of an SGPIO (SFF-8485) controller for four drives. The partner is the backplane; the rules are those of TASK.md."""

from bisect import bisect_left, bisect_right

SIGNALS = {"SCLOCK": "od", "SLOAD": "od", "SDATAOUT": "od", "SDATAIN": "in"}

PERIOD = (10_000, 10_500)
LOW, HIGH = 4_700, 4_400
SETUP, HOLD = 200, 4_400        # of SLOAD and SDATAOUT, at the falling edge of SCLOCK
VALID_AFTER_RISE = 4_200        # SDATAIN is right from here on, until HOLD after the falling edge
FORGIVE = 10                    # ns, in every measurement
ZEROS = (5, 24)                 # clocks of SLOAD low after the start
FIRST_EDGE = 200_000            # from the end of `start` to the first falling edge
FRESH = 20_000                  # a frame that ended so long before read_inputs has to be known
FRAME = 126_000                 # the longest
BITS = 12


def text(v):
    return "None" if v is None else "[" + " ".join(f"{x:03b}" for x in v) + "]"


def show(c):
    return f"lamps {text(c[0])} (fault-locate-activity, drive 0 first), pattern L3..L0 {c[1]:04b}"


class Backplane:
    def __init__(self, w):
        self.w, r = w, w.rng
        self.contents = []              # what the host was told to send: [given, done, (lamps, pattern)]
        self.sent = []                  # complete frames on SDATAIN: (time of their last falling edge, values)
        self.style = r.choice(["early", "late", "any", "any"])
        self.junk = r.random() < 0.6    # SDATAIN is wrong wherever it may be
        self.used = []

    # contents
    def draw(self, first=False):
        """New contents, other than all before; sometimes only the lamps or only the pattern change"""
        r = self.w.rng
        while True:
            lamps, pattern = tuple(r.randrange(8) for _ in range(4)), r.randrange(16)
            if first:
                pattern &= 14
            elif r.random() < 0.3:
                old = self.contents[-1][2]
                lamps, pattern = (lamps, old[1]) if r.random() < 0.6 else (old[0], pattern)
            if (lamps, pattern) not in [c[2] for c in self.contents]:
                return lamps, pattern

    async def give(self, command, contents):
        entry = [self.w.now, None, contents]
        self.contents.append(entry)
        got = await self.w.host(command, list(contents[0]), contents[1])
        entry[1] = self.w.now
        return got

    async def start(self):
        w = self.w
        await w.delay(w.rng.uniform(1e3, 300e3))
        for n in ("SCLOCK", "SLOAD", "SDATAOUT"):
            if w.level(n) != 1 or len(w.edges(n)) > 1:
                w.fail(f"{n} has to be high, and stay high, before the host's start")
        self.task = w.start(self.run())
        await self.give("start", self.draw(True))
        if not w.edges("SCLOCK")[1:] and await w.fall("SCLOCK", FIRST_EDGE + FORGIVE) is None:
            w.fail("no falling edge of SCLOCK within 200 us after start was done")

    async def set(self):
        await self.give("set_outputs", self.draw())

    async def read(self):
        """read_inputs, and whether its result is that of a frame that may be reported"""
        w, given = self.w, self.w.now
        got = await w.host("read_inputs")
        done = w.now
        ended = [i for i, (t, _) in enumerate(self.sent) if t <= given - FRESH]
        oldest = ended[-1] if ended else 0
        allowed = [v for t, v in self.sent[oldest:] if t <= done]
        if not ended:
            allowed = [None] + allowed
        try:
            value = None if got is None else tuple(int(x) for x in got)
        except (TypeError, ValueError):
            value = got
        if value not in allowed:
            hint = ""
            if value in [v for _, v in self.sent[:oldest]]:
                hint = "; that is an older frame"
            want = " or ".join(str(v and list(v)) for v in allowed[:4])
            w.check(False, f"read_inputs gave {got!r}, should be {want}{hint}")

    def initial_wait(self):
        """set_outputs comes at the earliest 600 us after the end of start"""
        return self.contents[0][1] + 600e3 - self.w.now

    # SDATAIN
    def put(self, bit):
        # a real backplane pulls low or lets go
        self.w.drive("SDATAIN", 0) if bit == 0 else self.w.release("SDATAIN")

    def late(self):
        r = self.w.rng
        return {"early": r.uniform(20, 300), "late": r.uniform(4_000, VALID_AFTER_RISE), "any": r.uniform(20, VALID_AFTER_RISE)}[self.style]

    async def run(self):
        """The device: finds the frames from SLOAD and sends three bits for each drive"""
        w, r = self.w, self.w.rng
        zeros, pos, value, bits = 0, None, None, []
        self.put(r.randrange(2))
        if await w.wait_level("SCLOCK", 0) is None:
            return
        while True:
            # the falling edge: SLOAD is sampled, and a bit of SDATAIN has been taken
            s = w.level("SLOAD")
            now = bits[pos] if pos is not None and pos < BITS else r.randrange(2)
            if pos is not None:
                pos += 1
            if s and pos is None and zeros < ZEROS[0]:
                w.fail(f"SLOAD was low at the first {zeros} falling edges of SCLOCK after start, and then high; should be low at {ZEROS[0]} to {ZEROS[1]}")
            if s and zeros >= 5:
                if pos is not None and pos != BITS:
                    w.fail(f"the SLOAD pulses that end two frames were {pos} clocks apart, should be {BITS}")
                if pos is not None:
                    self.sent.append((w.now, value))
                while value is None or value in self.used[-12:]:
                    value = tuple(r.randrange(8) for _ in range(4))
                self.used.append(value)
                bits = [v >> i & 1 for v in value for i in range(3)]
                pos = 0
            zeros = 0 if s else zeros + 1
            following = bits[pos] if pos is not None and pos < BITS else r.randrange(2)
            await w.delay(HOLD)
            if self.junk:
                self.put(1 - now)
            if await w.wait_level("SCLOCK", 1, 20_000) is None:
                w.fail("SCLOCK has stood low for more than 20 us; it has to run without a break")
            d = self.late()
            if self.junk:
                part = d * r.uniform(0.1, 0.9)
                await w.delay(part)
                self.put(1 - following)
                await w.delay(d - part)
            else:
                await w.delay(d)
            self.put(following)
            if await w.wait_level("SCLOCK", 0, 20_000) is None:
                w.fail("SCLOCK has stood high for more than 20 us; it has to run without a break")

    # what the controller did on its wires
    def verify(self):
        w, begin = self.w, self.contents[0][0]
        clock, load, data = (w.edges(n) for n in ("SCLOCK", "SLOAD", "SDATAOUT"))
        for n, e in (("SCLOCK", clock), ("SLOAD", load), ("SDATAOUT", data)):
            if e[0][1] != 1 or len(e) > 1 and e[1][0] < begin:
                w.fail(f"{n} has to be high, and stay high, before the host's start")
        falls = [t for t, v in clock[1:] if v == 0]
        rises = [t for t, v in clock[1:] if v == 1]
        said = set()

        def check(ok, kind, why):
            if not ok and kind not in said:
                said.add(kind)
                w.check(False, why)

        if not falls:
            w.fail("SCLOCK never fell after start")
        late = falls[0] - self.contents[0][1]
        check(late <= FIRST_EDGE + FORGIVE, "first", f"the first falling edge of SCLOCK came {late / 1e3:.1f} us after start was done, should be 200 us at most")
        # the clock
        for f, r in zip(falls, rises):
            check(r - f >= LOW - FORGIVE, "low", f"SCLOCK was low for {r - f:.0f} ns at {f / 1e3:.2f} us, should be {LOW} at least")
        for r, f in zip(rises, falls[1:]):
            check(f - r >= HIGH - FORGIVE, "high", f"SCLOCK was high for {f - r:.0f} ns at {r / 1e3:.2f} us, should be {HIGH} at least")
        for e, what in ((falls, "falling"), (rises, "rising")):
            for a, b in zip(e, e[1:]):
                check(PERIOD[0] - FORGIVE <= b - a <= PERIOD[1] + FORGIVE, "period",
                      f"{b - a:.0f} ns between two {what} edges of SCLOCK at {a / 1e3:.2f} us, should be {PERIOD[0]} to {PERIOD[1]}")

        def reader(edges):
            times = [t for t, _ in edges]
            return times, lambda t: edges[max(0, bisect_right(times, t) - 1)][1]
        load_t, load_at = reader(load)
        data_t, data_at = reader(data)

        def stable(times, name, f):
            a = bisect_right(times, f - SETUP + FORGIVE)
            b = bisect_left(times, f + HOLD - FORGIVE)
            if a < b and times[a] > 0:
                t = times[a]
                check(False, name, f"{name} changed {abs(t - f):.0f} ns {'before' if t < f else 'after'} the falling edge of SCLOCK at {f / 1e3:.2f} us; "
                                   f"it has to keep its level from {SETUP} ns before to {HOLD} ns after")
        for f in falls:
            stable(load_t, "SLOAD", f)
        # the clocks before the first frame
        sload = [load_at(f) for f in falls]
        zeros = sload.index(1) if 1 in sload else len(sload)
        if not ZEROS[0] <= zeros <= ZEROS[1]:
            w.fail(f"SLOAD was low at the first {zeros} falling edges of SCLOCK after start, and then high; should be low at {ZEROS[0]} to {ZEROS[1]}")
        # the frames
        first = zeros + 1
        for f in falls[first:]:
            stable(data_t, "SDATAOUT", f)
        n, last = (len(falls) - first) // BITS, 0
        if n < 3:
            w.fail(f"only {max(n, 0)} complete frames came")
        begins = [rises[first + BITS * k - 1] for k in range(n)]
        known = [c[2] for c in self.contents]
        for k in range(n):
            at = range(first + BITS * k, first + BITS * (k + 1))
            s, d, end = [sload[i] for i in at], [data_at(falls[i]) for i in at], falls[at[-1]]
            where = f"frame {k + 1} (from {begins[k] / 1e3:.2f} us)"
            if s[4:] != [0] * 7 + [1]:
                w.fail(f"{where}: SLOAD at its 12 falling edges was {''.join(map(str, s))}, should be L0 to L3, seven times 0, and 1")
            got = tuple(d[3 * i] | d[3 * i + 1] << 1 | d[3 * i + 2] << 2 for i in range(4)), s[0] | s[1] << 1 | s[2] << 2 | s[3] << 3
            # from the third frame that begins after a command was done, its contents have to be there
            oldest = max([0] + [i for i, c in enumerate(self.contents) if i and c[1] is not None and sum(c[1] < b for b in begins[:k + 1]) >= 3])
            oldest = max(oldest, last)
            newest = max(i for i, c in enumerate(self.contents) if c[0] <= end)
            allowed = known[oldest:newest + 1]
            if got not in allowed:
                hint = "; those are older contents" if got in known[:oldest] else ""
                w.fail(f"{where} had {show(got)}; should be {' or '.join(show(c) for c in allowed[-2:])}{hint}")
            last = known.index(got)

    async def finish(self):
        await self.w.delay(self.w.rng.uniform(5.2, 7) * FRAME)
        self.verify()


async def start(w):
    """Rest, start, the first frames, and read_inputs from the first moment on"""
    b = Backplane(w)
    await b.start()
    for _ in range(w.rng.randrange(3, 7)):
        await b.read()
        await w.delay(w.rng.uniform(0, 90e3))
    await b.finish()


async def lamps(w):
    """New lamps and patterns at any moment of a frame"""
    b = Backplane(w)
    await b.start()
    await w.delay(b.initial_wait() + w.rng.uniform(0, 200e3))
    for _ in range(w.rng.randrange(6, 10)):
        await b.set()
        await w.delay(w.rng.choice([w.rng.uniform(0, 250e3), w.rng.uniform(500e3, 900e3)]))
    await b.finish()


async def inputs(w):
    """The drives' bits change in every frame"""
    b = Backplane(w)
    await b.start()
    await w.delay(w.rng.uniform(300e3, 700e3))
    for _ in range(w.rng.randrange(12, 20)):
        await b.read()
        await w.delay(w.rng.choice([0, w.rng.uniform(0, 300e3)]))
    await b.finish()


async def both(w):
    """Commands straight after one another, in any order"""
    b = Backplane(w)
    await b.start()
    await w.delay(b.initial_wait())
    for _ in range(w.rng.randrange(3, 6)):
        for _ in range(w.rng.randrange(2, 4)):
            await b.set()
        for _ in range(w.rng.randrange(1, 4)):
            await b.read()
        await w.delay(w.rng.uniform(0, 800e3))
    await b.finish()


async def quiet(w):
    """Milliseconds without a command, then commands again"""
    b = Backplane(w)
    await b.start()
    await w.delay(w.rng.uniform(4e6, 15e6))
    await b.read()
    await b.set()
    await w.delay(w.rng.uniform(1e6, 5e6))
    await b.set()
    await b.read()
    await b.finish()


SCENARIOS = {"start": (start, 20_000), "lamps": (lamps, 30_000), "inputs": (inputs, 40_000), "both": (both, 50_000), "quiet": (quiet, 40_000)}
