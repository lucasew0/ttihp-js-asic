"""My own judge for TASK.md. The partner only needs the clock: it sends a random bit in every clock and remembers it. All checks are made at the end,
on everything that the three wires did, with the limits of the page (10 ns forgiven, as the page says)."""
import bisect

SIGNALS = {"SCLOCK": "od", "SLOAD": "od", "SDATAOUT": "od", "SDATAIN": "in"}
EPS = 10.01


class Bus:
    def __init__(self, w, corner=None):
        self.w, self.sent, self.sets, self.reads = w, [], [], []
        self.mode = corner or w.rng.choice(["late", "early", "wild"])
        w.drive("SDATAIN", w.rng.randrange(2))
        w.start(self.backplane())

    async def backplane(self):
        """A bit is right from 4,200 after the rise until 4,400 after the fall; outside of that the wire is wrong or noisy"""
        w = self.w
        bit = w.rng.randrange(2)
        while True:
            t = await w.fall("SCLOCK")
            self.sent.append(bit)
            await w.until(t + (4400 if self.mode != "early" else w.rng.uniform(4400, 4700)))
            old, bit = bit, self.choose()
            w.drive("SDATAIN", 1 - old if self.mode != "early" else 1 - bit)
            if self.mode == "wild":
                w.start(self.noise(w.now + 3000))
            r = await w.rise("SCLOCK")
            if self.mode == "early":
                await w.until(r + w.rng.uniform(0, 300))
            else:
                await w.until(r + 4200 - 400 * w.rng.random())
                w.drive("SDATAIN", 1 - bit)
                await w.until(r + 4200)
            w.drive("SDATAIN", bit)

    def choose(self):
        return self.w.rng.randrange(2)

    async def noise(self, end):
        while self.w.now < end - 400:
            self.w.drive("SDATAIN", self.w.rng.randrange(2))
            await self.w.delay(self.w.rng.uniform(20, 400))

    async def start(self, lamps=None, pattern=None):
        rng = self.w.rng
        await self.put("start", lamps or self.lamps(), pattern if pattern is not None else rng.randrange(8) * 2)

    async def set(self, lamps=None, pattern=None):
        await self.put("set_outputs", lamps or self.lamps(), pattern if pattern is not None else self.w.rng.randrange(16))

    def lamps(self):
        return [self.w.rng.randrange(8) for _ in range(4)]

    async def put(self, name, lamps, pattern):
        given = self.w.now
        r = await self.w.host(name, list(lamps), pattern)
        self.w.check(r is None, f"{name} gives {r!r}")
        self.sets.append((given, self.w.now, (tuple(lamps), pattern)))

    async def read(self):
        given = self.w.now
        r = await self.w.host("read_inputs")
        self.reads.append((given, self.w.now, r))
        return r

    def verdict(self):
        w, chk = self.w, self.w.check
        end = w.now
        wires = {n: w.edges(n) for n in ("SCLOCK", "SLOAD", "SDATAOUT")}
        for n, e in wires.items():
            chk(e[0][1] == 1, f"{n} is not at rest at the beginning")
        for n in wires:
            chk(all(v in (0, None) for _, v in w.chip_drives(n)), f"{n} driven high")
        if not self.sets:
            chk(all(len(e) == 1 for e in wires.values()), "a wire moved before start")
            return
        given, done, _ = self.sets[0]
        for n, e in wires.items():
            chk(all(t >= given for t, _ in e[1:]), f"{n} moved before start")
        clk = wires["SCLOCK"][1:]
        falls, rises = [t for t, v in clk if not v], [t for t, v in clk if v]
        if not chk(falls and clk[0][1] == 0, "no clock"):
            return
        chk(given <= falls[0] <= done + 200e3, f"first falling edge {falls[0] - done:.0f} after start")
        for what, es in (("fall", falls), ("rise", rises)):
            for a, b in zip(es, es[1:]):
                chk(10000 - EPS <= b - a <= 10500 + EPS, f"{b - a:.0f} from {what} to {what} at {a:.0f}")
        for (a, va), (b, _) in zip(clk, clk[1:]):
            chk(b - a >= (4400 if va else 4700) - EPS, f"SCLOCK {va} for {b - a:.0f} at {a:.0f}")
        chk(end - falls[-1] <= 10500 + EPS, "the clock has stopped")

        def level(n, t):
            e = wires[n]
            return e[bisect.bisect_right(e, (t, 2)) - 1][1]
        load = [level("SLOAD", t) for t in falls]
        data = [level("SDATAOUT", t) for t in falls]
        if 1 not in load:
            chk(len(load) <= 24, "no frame ever begins")
            first = len(falls)
        else:
            first = load.index(1) + 1
            chk(5 <= first - 1 <= 24, f"SLOAD 0 at {first - 1} falling edges before the first frame")
        for n, since in (("SLOAD", 0), ("SDATAOUT", first)):
            for t, _ in wires[n][1:]:
                i = bisect.bisect_right(falls, t)           # falls[i - 1] <= t < falls[i]
                if i < len(falls) and i >= since:
                    chk(falls[i] - t >= 200 - EPS, f"{n} setup {falls[i] - t:.0f} at {t:.0f}")
                if i - 1 >= since:
                    chk(t - falls[i - 1] >= 4400 - EPS, f"{n} hold {t - falls[i - 1]:.0f} at {t:.0f}")
        # frames that have begun, whole or not
        self.frames = (len(falls) - first) // 12
        begin = [rises[first + 12 * k - 1] for k in range(self.frames)]
        complete = [falls[first + 12 * k + 11] for k in range(self.frames)]
        last = 0
        for k in range(self.frames):
            l, d = load[first + 12 * k:][:12], data[first + 12 * k:][:12]
            chk(l[4:] == [0] * 7 + [1], f"SLOAD in frame {k}: {l}")
            got = (tuple(d[i] | d[i + 1] << 1 | d[i + 2] << 2 for i in (0, 3, 6, 9)), sum(b << i for i, b in enumerate(l[:4])))
            need = 0
            for j, (_, dn, _) in enumerate(self.sets):      # frames that began after command j was done, before this one
                if sum(dn < b for b in begin[:k]) >= 2:
                    need = j
            may = [j for j, s in enumerate(self.sets) if j >= max(need, last) and s[0] <= begin[k] and s[2] == got]
            if chk(may, f"frame {k} at {begin[k]:.0f} has {got}, allowed from command {max(need, last)} on: {self.sets[max(need, last):][:3]}"):
                last = may[0]
        ins = []
        for k in range(self.frames):
            b = self.sent[first + 12 * k:][:12]
            ins.append([b[i] | b[i + 1] << 1 | b[i + 2] << 2 for i in (0, 3, 6, 9)])
        for g, d, r in self.reads:
            old = [k for k in range(self.frames) if complete[k] <= g - 20e3]
            ok = ([] if old else [None]) + [ins[k] for k in range(old[-1] if old else 0, self.frames) if complete[k] <= d]
            chk(r in ok, f"read_inputs at {g:.0f} gives {r}, right would be {ok}")
        w.note(f"{self.frames} frames, {len(self.sets)} contents, {len(self.reads)} reads, {first} clocks before, {self.mode}")


async def quiet(w):
    b = Bus(w)
    for _ in range(20):
        w.drive("SDATAIN", w.rng.randrange(2))
        await w.delay(w.rng.uniform(1e3, 200e3))
    b.verdict()


async def example(w):
    b = Bus(w)
    bits = [1, 0, 0, 1, 1, 0, 0, 0, 0, 1, 0, 1]
    await w.delay(w.rng.uniform(0, 50e3))
    await b.start([1, 3, 4, 0], 6)
    while 1 not in [v for t, v in w.edges("SLOAD")[2:]]:        # the partner finds its place: a 1 on SLOAD
        await w.delay(500)
    i = [0]
    await w.fall("SCLOCK")                                       # the clock with the 1; the bit for clock 0 is chosen after it

    def choose():
        i[0] += 1
        return bits[(i[0] - 1) % 12]
    b.choose = choose
    await w.delay(260e3)
    r = await b.read()
    w.check(r == [1, 3, 0, 5], f"example: {r}")
    b.verdict()


async def mix(w):
    """everything in any order, with pauses of any length"""
    b = Bus(w)
    await w.delay(w.rng.choice([0, w.rng.uniform(0, 300e3)]))
    await b.start()
    t = w.now
    for _ in range(25):
        c = w.rng.random()
        if c < 0.45 and w.now >= t + 600e3:
            await b.set()
        else:
            await b.read()
        if w.rng.random() < 0.6:
            await w.delay(w.rng.choice([10, 100, 400]) * 1e3 * w.rng.random())
    await w.delay(500e3)
    b.verdict()


async def burst(w):
    """many commands without a pause; the last one has to go out"""
    b = Bus(w)
    await b.start()
    await w.delay(600e3)
    for _ in range(4):
        for _ in range(w.rng.randrange(2, 20)):
            await b.set()
        await w.delay(w.rng.uniform(0, 600e3))
    await w.delay(500e3)
    b.verdict()


async def opposite(w):
    """contents with all bits turned over, so that any mixture shows"""
    b = Bus(w)
    await b.start([7] * 4, 14)
    await w.delay(600e3)
    for i in range(30):
        a = b.lamps()
        p = w.rng.randrange(16)
        await b.set(a, p)
        await w.delay(w.rng.uniform(0, 260e3))
        await b.set([7 - x for x in a], 15 - p)
        await w.delay(w.rng.uniform(0, 130e3))
    await w.delay(500e3)
    b.verdict()


async def hammer(w):
    """reads from the first moment on, None at first"""
    b = Bus(w)
    await b.start()
    for _ in range(40):
        await b.read()
        if w.rng.random() < 0.3:
            await w.delay(w.rng.uniform(0, 30e3))
    w.check(b.reads[-1][2] is not None, "still None")
    b.verdict()


async def patience(w):
    """nobody asks for many milliseconds"""
    b = Bus(w)
    await b.start()
    await w.delay(w.rng.uniform(5e6, 70e6))
    await b.read()
    await b.set()
    await b.read()
    await w.delay(w.rng.uniform(300e3, 400e3))
    await b.read()
    b.verdict()


async def soonest(w):
    """set_outputs exactly 600 us after start, twice, and never again"""
    b = Bus(w)
    await b.start()
    await w.delay(600e3)
    await b.set()
    await b.set()
    await w.delay(3e6)
    await b.read()
    b.verdict()


SCENARIOS = {"quiet": (quiet, 10_000), "example": (example, 3_000), "mix": (mix, 20_000), "burst": (burst, 20_000), "opposite": (opposite, 30_000),
             "hammer": (hammer, 10_000), "patience": (patience, 90_000), "soonest": (soonest, 10_000)}
for c in ("late", "early", "wild"):
    async def f(w, c=c):
        b = Bus(w, c)
        await b.start()
        for _ in range(60):
            await b.read()
            await w.delay(w.rng.uniform(0, 150e3))
        b.verdict()
    SCENARIOS["inputs " + c] = (f, 20_000)
