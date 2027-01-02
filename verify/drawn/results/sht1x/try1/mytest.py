"""Judge for the SHT1x controller, from TASK.md. An online sensor, then a strict check of every edge of the run."""
SIGNALS = {"SCK": "out", "DATA": "od"}

MS = 1e6
EPS = 0.01


def crc_byte(data):
    r = 0
    for b in data:
        r ^= b
        for _ in range(8):
            r = (r << 1 ^ 0x31 if r & 0x80 else r << 1) & 0xFF
    return sum((r >> i & 1) << (7 - i) for i in range(8))


assert crc_byte([5, 0x09, 0x31]) == 0x1A and crc_byte([5, 0x0A, 0x5C]) == 0x41


class Exchange:
    """What the sensor does in one exchange, and what the result has to be"""
    def __init__(self, rng, kind, delay="random", ready="random", value=None, flip=None):
        self.kind, self.delay = kind, delay
        self.ready = {"random": rng.uniform(56, 80), "fast": 56.0, "slow": 80.0}[ready] * MS
        v = rng.choice([0, 4095, 2353, 0xA5C, 1, 2048, 0x555, 0xAAA] + [rng.randrange(4096)] * 12) if value is None else value
        self.bytes = [v >> 8, v & 0xFF]
        c = crc_byte([5] + self.bytes)
        if kind == "crc":
            c ^= flip if flip else rng.choice([1 << rng.randrange(8), rng.randrange(1, 256)])
        self.bytes.append(c)
        self.result = {"good": v, "crc": "crc wrong", "nack": "no acknowledge"}[kind]


class Sensor:
    def __init__(self, w):
        self.w = w
        self.chip_low_ok = []                    # (from, to): the chip may pull DATA low only here

    def put(self, x, level):
        w = self.w
        d = {"fast": 0.0, "slow": 500.0}.get(x.delay)
        if d is None:
            d = w.rng.choice([0.0, 500.0, w.rng.uniform(0, 500), w.rng.uniform(0, 500)])

        async def later():
            if d:
                await w.delay(d)
            w.drive("DATA", level)
        if d:
            w.start(later())
        else:
            w.drive("DATA", level)

    async def sck(self, kind, timeout=2 * MS, what="next edge of SCK"):
        t = await getattr(self.w, kind)("SCK", timeout)
        if t is None:
            self.w.fail(f"{what}: no {kind} within {timeout / 1000} us")
        return t

    async def start_rest(self, t_rise):
        """The transmission start after its first rising edge"""
        w, last, times = self.w, t_rise, [t_rise]
        for name, level in (("DATA", 0), ("SCK", 0), ("SCK", 1), ("DATA", 1), ("SCK", 0)):
            got = await w.edge(["SCK", "DATA"], "any", 2 * MS)
            if got is None:
                w.fail("transmission start: an edge is missing")
            if got[0] != name or w.level(name) != level:
                w.fail(f"transmission start: {got} instead of {name} to {level}")
            need = 700 if name == "SCK" and level == 1 else 250
            w.check(got[1] - last >= need - EPS, f"transmission start: {got[1] - last} ns before {name} goes to {level}")
            last = got[1]
            times.append(last)
        w.check(times[2] - times[0] >= 700 and times[5] - times[3] >= 700, "transmission start: SCK high too short")
        self.chip_low_ok.append((times[1], times[4]))
        return last

    def clock(self, rise, fall, before):
        w = self.w
        w.check(700 - EPS <= fall - rise <= 1800 + EPS, f"SCK high for {fall - rise} ns")
        if before is not None:
            w.check(1800 - EPS <= rise - before <= 2500 + EPS, f"SCK period {rise - before} ns")

    async def one(self, x, earliest):
        """One exchange. Gives the time of the last edge"""
        w = self.w
        t = await self.sck("rise", 5 * MS + 1 + max(0, earliest - w.now), "begin of the exchange")
        w.check(t >= earliest, "SCK moved before the command was given")
        w.check(w.level("DATA") == 1, "DATA low at the begin")
        fell = await self.start_rest(t)
        got, before = 0, None
        for i in range(8):
            r = await self.sck("rise")
            bit = w.level("DATA")
            got = got << 1 | bit
            if not bit:
                self.chip_low_ok.append((fell, None))
            f = await self.sck("fall")
            if not bit:
                self.chip_low_ok[-1] = (fell, f + 1900)     # must be gone before the next rise; the drive check looks closer
            self.clock(r, f, before)
            before, fell = r, f
        w.check(got == 0x05, f"command {got:#04x}")
        if x.kind != "nack":
            self.put(x, 0)
        r = await self.sck("rise")
        w.check(w.chip_side() != 0, "the chip pulls DATA in the sensor's acknowledge")
        self.clock_rise_ok = r
        f = await self.sck("fall")
        self.clock(r, f, before)
        if x.kind == "nack":
            return await self.reset(f)
        self.put(x, 1)
        w.released_from = f
        quiet = await w.edge("SCK", "any", x.ready)
        if quiet is not None:
            w.fail("SCK moved during the measurement")
        ready = w.now
        w.check(abs(ready - f - x.ready) < 1, "judge: ready")
        w.drive("DATA", 0)
        self.no_low.append((f, ready + 1))
        before = None
        for n, byte in enumerate(x.bytes):
            for i in range(8):
                r = await self.sck("rise", 2 * MS, "first clock after ready" if n == i == 0 else "data bit")
                w.check(w.level("DATA") == (byte >> (7 - i) & 1), f"byte {n} bit {i}: somebody else holds DATA")
                f = await self.sck("fall")
                self.clock(r, f, before)
                self.no_low.append((r, f))
                before = r
                self.put(x, byte >> (6 - i) & 1 if i < 7 else 1)
            fell = f
            r = await self.sck("rise")
            level = w.level("DATA")
            w.check(level == (1 if n == 2 else 0), f"byte {n}: acknowledge is {level}")
            f = await self.sck("fall")
            w.check(w.level("DATA") == level, "acknowledge: DATA changed while SCK was high")
            self.clock(r, f, before)
            before = None
            if n < 2:
                self.chip_low_ok.append((fell, f + 2 * MS))
                self.put(x, x.bytes[n + 1] >> 7)
        return f

    async def reset(self, fell):
        w, n, before = self.w, 0, None
        while True:
            r = await self.sck("rise", 2 * MS, "connection reset")
            w.check(w.level("DATA") == 1, "connection reset: DATA low")
            got = await w.edge(["SCK", "DATA"], "any", 2 * MS)
            if got is None:
                w.fail("connection reset: SCK stays high")
            if got[0] == "DATA":
                w.check(r - fell >= 700, "low before the start")
                w.check(got[1] - r >= 250 - EPS, "start of the reset: DATA too early")
                break
            self.clock(r, got[1], before)
            before, fell = r, got[1]
            n += 1
            if n > 64:
                w.fail("connection reset: more than 64 clocks")
        w.check(9 <= n <= 64, f"connection reset with {n} clocks")
        times, last = [r, got[1]], got[1]
        for name, level in (("SCK", 0), ("SCK", 1), ("DATA", 1), ("SCK", 0)):
            g = await w.edge(["SCK", "DATA"], "any", 2 * MS)
            if g is None or g[0] != name or w.level(name) != level:
                w.fail(f"start of the reset: {g} instead of {name} to {level}")
            w.check(g[1] - last >= (700 if (name, level) == ("SCK", 1) else 250) - EPS, "start of the reset: too fast")
            last = g[1]
            times.append(last)
        self.chip_low_ok.append((times[1], times[4]))
        return last


def side_level(w):
    d = w.chip_drives("DATA", 0)
    return d[-1][1] if d else None


def final(w, s, starts):
    """Rules for all edges of the run. starts: times inside which DATA may move while SCK is high are found from the wire itself"""
    sck = w.edges("SCK", 0)
    for (a, x), (b, y) in zip(sck, sck[1:]):
        w.check(x != y, "judge: double edge")
        w.check(a == 0 or b - a >= 700 - EPS, f"SCK {'high' if x else 'low'} for only {b - a} ns at {a}")
    rises = [t for t, v in sck if v == 1]
    falls = [t for t, v in sck if v == 0]
    drives = w.chip_drives("DATA", 0)
    low = None
    highs = []                                   # (rise, fall)
    for t, v in sck:
        if v:
            up = t
        elif sck[0][1] or t > sck[0][0]:
            highs.append((up, t))
    allowed = []                                 # the same, intervals that touch joined: zeros that follow each other are one long low
    for a, b in sorted(s.chip_low_ok):
        if allowed and a <= allowed[-1][1] + EPS:
            allowed[-1][1] = max(b, allowed[-1][1])
        else:
            allowed.append([a, b])
    in_start = [iv for iv in s.chip_low_ok if any(r < iv[0] < f for r, f in highs)]
    for t, v in drives:
        w.check(v != 1, "DATA driven high")
        if low is not None and v != 0:
            good = any(a - EPS <= low and t <= b + EPS for a, b in allowed)
            w.check(good, f"the chip pulled DATA low from {low} to {t}, not allowed there")
            low = None
        elif v == 0 and low is None:
            low = t
        if t == 0:                               # the state at the begin, not a change
            continue
        if any(abs(t - x) < EPS for iv in in_start for x in iv):
            continue
        for r, f in highs:
            w.check(not r - EPS <= t <= f + EPS, f"the chip changed DATA at {t} while SCK was high")
        nr = min((r for r in rises if r > t), default=None)
        pf = max((f for f in falls if f <= t), default=None)
        w.check(nr is None or nr - t >= 100, f"DATA changed {nr and nr - t} ns before a rise")
        w.check(pf is None or t - pf >= 10, f"DATA changed {pf and t - pf} ns after a fall, at {t} to {v}")
    w.check(low is None, "the chip still pulls DATA at the end")
    for a, b in s.no_low:
        cur = None
        for t, v in drives:
            if t <= a:
                cur = v
            elif t < b:
                w.check(v != 0, "the chip pulled DATA in the measurement or a data bit")
        w.check(cur != 0, "the chip pulled DATA in the measurement or a data bit")


async def session(w, plan, host):
    """plan: exchanges. host: "await" (one after another), "queue" (all commands at once), "pause", "midway" """
    w.chip_side = lambda: side_level(w)
    s = Sensor(w)
    s.no_low = []
    w.check(w.level("SCK") == 0 and w.level("DATA") == 1, "not at rest after loading")
    pre = await w.edge(["SCK", "DATA"], "any", w.rng.choice([1, 100, 3_000, 300_000]))
    w.check(pre is None, "moved before the first command")
    tasks, done, ends = [], [], []
    def give():
        async def watch(i, at):
            r = await tasks[i]
            done.append((w.now, r))
        tasks.append(w.host("measure"))
        w.start(watch(len(tasks) - 1, w.now))
    async def in_time(i, x, last, still=False):
        """The result of exchange i comes within 5 ms, is right, and (still) nothing moves until then"""
        while len(done) <= i and w.now < last + 5 * MS:
            if still:
                moved = await w.edge(["SCK", "DATA"], "any", 2_000)
                if moved is not None:
                    w.fail(f"{moved[0]} moved after the end of the exchange")
            else:
                await w.delay(2_000)
        if len(done) <= i:
            w.fail("no result 5 ms after the last edge")
        w.check(done[i][1] == x.result and type(done[i][1]) is type(x.result), f"result {done[i][1]!r}, should be {x.result!r}")
    if host == "queue":
        for _ in plan:
            give()
    for i, x in enumerate(plan):
        if host == "midway":                     # the next command comes while this exchange is under way
            if i == 0:
                give()
            if i + 1 < len(plan):
                async def later(d):
                    await w.delay(d)
                    give()
                w.start(later(w.rng.choice([30_000, 1 * MS, 40 * MS]) if x.kind != "nack" else 30_000))
        elif host != "queue":
            give()
        last = await s.one(x, w.now if host in ("await", "pause") else 0)
        ends.append(last)
        w.check(len(done) <= i, "the result came before the end of the exchange")
        if host in ("queue", "midway"):          # the next command is there already: its exchange may begin right after the result
            w.start(in_time(i, x, last))
            continue
        await in_time(i, x, last, True)
        if host == "pause":
            idle = await w.edge(["SCK", "DATA"], "any", w.rng.choice([1_000, 100_000, 12 * MS]))
            w.check(idle is None, "moved without a command")
    idle = await w.edge(["SCK", "DATA"], "any", 12 * MS)
    w.check(idle is None, "moved without a command, at the end")
    w.check(w.level("SCK") == 0 and w.level("DATA") == 1, "not at rest at the end")
    w.check(len(done) == len(plan), f"{len(done)} results for {len(plan)} commands")
    firsts = [t for t, v in w.edges("SCK", 0) if v == 1]
    for i in range(len(plan) - 1):
        after = min(t for t in firsts if t > ends[i])
        w.check(after >= done[i][0], "an exchange began before the result of the one before")
    final(w, s, None)


def scenario(kinds, host, **how):
    async def run(w):
        ks = kinds(w.rng) if callable(kinds) else kinds
        await session(w, [Exchange(w.rng, k, **how) for k in ks], host)
    return run, 100_000 * 6


mix = lambda r: [r.choice(["good", "crc", "nack", "nack"]) for _ in range(5)]
SCENARIOS = {
    "one": scenario(["good"], "await"),
    "fastest sensor": scenario(["good", "good"], "await", delay="fast", ready="fast"),
    "slowest sensor": scenario(["good", "good"], "await", delay="slow", ready="slow"),
    "zero": scenario(["good"], "await", value=0),
    "4095": scenario(["good"], "await", value=4095),
    "examples": scenario(lambda r: ["good"], "await", value=2353),
    "crc wrong": scenario(["crc", "good"], "await"),
    "crc wrong, last bit": scenario(["crc"], "await", flip=1),
    "crc wrong, first bit": scenario(["crc"], "await", flip=128),
    "no acknowledge": scenario(["nack"], "await"),
    "many without acknowledge": scenario(["nack"] * 12, "queue"),
    "after no acknowledge": scenario(["nack", "good", "nack", "crc", "good"], "await"),
    "queue": scenario(mix, "queue"),
    "pauses": scenario(mix, "pause"),
    "midway": scenario(mix, "midway"),
}
