"""My judge for the DS1302 task, written from TASK.md: a controller with its own copy of the contents, and a check of everything the chip did with IO."""
SIGNALS = {"CE": "in", "SCLK": "in", "IO": "io-down"}
IDLE = {"CE": 0, "SCLK": 0}
bcd = lambda v: v // 10 << 4 | v % 10


def clock_values(r):
    h = bcd(r.randrange(24)) if r.random() < .5 else 0x80 | r.choice([0, 0x20]) | bcd(r.randrange(1, 13))
    return [bcd(r.randrange(60)) | r.choice([0, 0x80]), bcd(r.randrange(60)), h, bcd(r.randrange(1, 29)), bcd(r.randrange(1, 13)),
            r.randrange(1, 8), bcd(r.randrange(100)), r.choice([0, 0, 0x80]), r.randrange(256)]


def ram_values(r, n=31):
    return [r.choice([0, 255, r.randrange(256), r.randrange(256)]) for _ in range(n)]


class Ctl:
    """speed: 'fast' every time at its limit; 'slow' long phases; 'mix' each phase drawn on its own; 'even' one rate for a transfer"""

    def __init__(self, w, speed="mix"):
        self.w, self.r, self.speed = w, w.rng, speed
        self.clock = self.ram = None
        self.must = []                      # (from, to, bit): driven with this level all the time
        self.may = [(-1e9, -1e9)]           # the chip may drive only in these
        self.ce_fell = -1e9
        self.was_read = False
        self.even = 250
        self.transfers = 0

    def phase(self):
        r = self.r
        if self.speed == "fast":
            return 250
        if self.speed == "slow":
            return r.choice([60000, r.uniform(5000, 60000)])
        if self.speed == "even":
            return self.even
        x = r.random()
        return 250 if x < .35 else r.uniform(250, 400) if x < .7 else r.uniform(250, 3000) if x < .985 else r.uniform(3000, 60000)

    def gap(self, least):
        x = self.r.random()
        return least if self.speed == "fast" or x < .5 else least + self.r.uniform(0, 300) if x < .8 else least + self.r.uniform(0, 8000)

    async def setup(self):
        r, w = self.r, self.w
        self.even = r.choice([250, 251, 258.3, 266, 300, 500, 1000, r.uniform(250, 5000)])
        self.clock, self.ram = clock_values(r), ram_values(r)
        todo = [("set_clock", self.clock), ("set_ram", self.ram)]
        r.shuffle(todo)
        for c, v in todo:
            await w.host(c, list(v))
        await w.delay(5000)

    async def noise(self, until):
        """IO means nothing in this time: move it about"""
        w, r = self.w, self.r
        while True:
            left = until - w.now
            if left <= 0.01:
                return
            d = r.choice([left, r.uniform(5, 120)])
            if d >= left:
                await w.until(until)
                return
            await w.delay(d)
            r.choice([lambda: w.drive("IO", 0), lambda: w.drive("IO", 1), lambda: w.release("IO")])()

    async def sent_bit(self, bit, low_from, low):
        """one pulse at which the chip takes a bit; the low phase before it lasts until low_from + low"""
        w = self.w
        edge = low_from + low
        tight = self.r.random() < .7
        early = 50 if tight else self.r.uniform(50, low - 1)
        await self.noise(max(w.now, edge - early))
        w.drive("IO", bit)
        await w.until(edge)
        w.drive("SCLK", 1)
        await w.until(edge + (70 if tight else self.r.uniform(70, 249)))
        if tight:
            w.drive("IO", 1 - bit)
        return edge

    async def begin(self):
        w = self.w
        await w.until(max(w.now, self.ce_fell + self.gap(1000)))
        w.drive("CE", 1)
        self.transfers += 1
        return w.now

    async def others(self, pulses=None):
        """traffic for others while CE is 0"""
        w, r = self.w, self.r
        t = max(w.now, self.ce_fell + self.gap(1000))
        await self.noise_from_ce(t)
        for _ in range(pulses if pulses is not None else r.choice([1, 7, 8, 9, 16, 24, r.randrange(1, 40)])):
            w.drive("SCLK", 1)
            await self.noise(w.now + min(self.phase(), 3000))
            w.drive("SCLK", 0)
            t = w.now
            await self.noise(w.now + min(self.phase(), 3000))
        await w.until(max(w.now, t + 60))
        # CE may rise 60 after the last falling edge: half of the time a last short one
        if r.random() < .5:
            w.drive("SCLK", 1)
            await self.noise(w.now + 250)
            w.drive("SCLK", 0)
            await self.noise(w.now + 60)
        # IO keeps what it has: nobody says that it rests before CE rises

    async def noise_from_ce(self, until):
        w = self.w
        await w.until(min(until, max(w.now, self.ce_fell + 100)))
        await self.noise(until)

    async def end(self, last_fall):
        w = self.w
        if last_fall is not None:
            x = self.r.random()
            await w.until(max(w.now, last_fall + (60 if self.speed == "fast" or x < .4 else self.r.uniform(60, 300) if x < .8 else self.phase())))
        w.drive("CE", 0)
        self.ce_fell = w.now

    async def send(self, bits, last_release=False):
        """bits with pulses from the controller. Gives the time of the last falling edge. last_release: IO is let go by then"""
        w = self.w
        t0 = w.now
        low = self.gap(1000)
        for i, b in enumerate(bits):
            edge = await self.sent_bit(b, t0, low)
            high = self.phase()
            if last_release and i == len(bits) - 1:
                x = self.r.random()
                at = edge + (70 if x < .3 else high if x < .7 else self.r.uniform(70, high))
                await self.noise(at)
                w.release("IO")
                await w.until(edge + high)
            else:
                await self.noise(edge + high)
            w.drive("SCLK", 0)
            t0, low = w.now, self.phase()
        return t0 if bits else None

    @staticmethod
    def bits(*bytes_):
        return [b >> i & 1 for b in bytes_ for i in range(8)]

    async def nothing(self):
        """CE without a pulse"""
        w = self.w
        t = await self.begin()
        await self.noise(t + self.gap(1000))
        await self.end(None)

    async def write(self, cmd, data, cut=None):
        """cut: only so many pulses"""
        await self.begin()
        bits = self.bits(cmd, *data)
        if cut is not None:
            bits = bits[:cut]
        fall = await self.send(bits)
        if fall is None:
            await self.w.delay(1000)
        await self.end(fall)
        self.store(cmd, [sum(b << i for i, b in enumerate(bits[k:k + 8])) for k in range(8, len(bits) - 7, 8)], len(bits))

    def store(self, cmd, data, n):
        if n < 8 or not cmd & 0x80 or cmd & 1:
            return
        a, ram, wp = cmd >> 1 & 31, cmd >> 6 & 1, self.clock[7] >> 7
        if wp and cmd != 0x8E or not data:
            return
        if ram:
            for i, v in enumerate(data):
                self.ram[i if a == 31 else a] = v
        elif a == 31:
            if len(data) == 8:
                self.clock[:8] = data
        else:
            self.clock[a] = data[0]

    async def read(self, cmd, n=None, extra=None, early=None):
        """n bits of the answer are taken at rising edges; extra: one more pulse; early: CE falls so long after the last falling edge"""
        w, r = self.w, self.r
        a, ram = cmd >> 1 & 31, cmd >> 6 & 1
        src = self.ram if ram else self.clock[:8]
        answer = self.bits(*src) if a == 31 else self.bits(self.ram[a] if ram else self.clock[a])
        n = len(answer) if n is None else n
        extra = (r.random() < .5) if extra is None else extra
        await self.begin()
        fall = await self.send(self.bits(cmd), last_release=True)
        got = []
        pulses = n + (1 if extra else 0)
        for i in range(pulses):
            low = self.phase()
            rise = fall + low
            await w.until(rise)
            if i < len(answer):
                got.append(w.level("IO"))
                self.must.append((fall + 200, rise, answer[i]))
            self.may.append((fall, rise + 70))
            w.drive("SCLK", 1)
            await w.until(rise + self.phase())
            w.drive("SCLK", 0)
            fall = w.now
        # the low phase in which CE falls
        if early is not None:
            await w.until(fall + early)
            w.drive("CE", 0)
            self.ce_fell = w.now
        else:
            await self.end(fall)
        if pulses < len(answer):
            self.must.append((fall + 200, self.ce_fell, answer[pulses]))
        self.may.append((fall, self.ce_fell + 70))
        w.check(got == answer[:len(got)], f"command {cmd:02X}: read {got}, should be {answer[:len(got)]}")

    async def ignored(self):
        """bit 7 of the command is 0"""
        r = self.r
        cmd = r.randrange(128)
        await self.begin()
        fall = await self.send(self.bits(cmd, *[r.randrange(256) for _ in range(r.choice([0, 1, 1, 2, 8, 31]))]))
        await self.end(fall)

    async def host_look(self):
        w = self.w
        await w.until(max(w.now, self.ce_fell + 20000))
        c = await w.host("get_clock")
        w.check(c == self.clock, f"get_clock {c}, should be {self.clock}")
        m = await w.host("get_ram")
        w.check(m == self.ram, f"get_ram {m}, should be {self.ram}")
        await w.delay(5000)

    async def host_set(self):
        w, r = self.w, self.r
        await w.until(max(w.now, self.ce_fell + 20000))
        if r.random() < .5:
            self.clock = clock_values(r)
            await w.host("set_clock", list(self.clock))
        else:
            self.ram = ram_values(r)
            await w.host("set_ram", list(self.ram))
        await w.delay(5000)

    def verdict(self):
        """everything that the chip did with IO, against must and may"""
        w = self.w
        log = w.chip_drives("IO")
        spans = [(t, log[i + 1][0] if i + 1 < len(log) else w.now, v) for i, (t, v) in enumerate(log)]
        eps = 0.01
        may = sorted(self.may)
        k = 0
        for a, b, v in spans:
            if v is None:
                continue
            while k < len(may) - 1 and may[k][1] + eps < a:
                k += 1
            w.check(may[k][0] - eps <= a and b <= may[k][1] + eps, f"the chip drives IO from {a:.1f} to {b:.1f}, allowed near there: {may[k][0]:.1f} to {may[k][1]:.1f}")
        k = 0
        for a, b, bit in self.must:
            if b <= a:
                continue
            while k and spans[k][0] > a:
                k -= 1
            while k < len(spans) - 1 and spans[k][1] <= a + eps:
                k += 1
            s = spans[k]
            w.check(s[0] <= a + eps and s[1] >= b - eps and s[2] == bit, f"IO should be {bit} from {a:.1f} to {b:.1f}, the chip: {spans[k:k + 2]}")


def writes(c):
    r = c.r
    x = r.random()
    if x < .3:
        return 0xC0 | r.randrange(31) << 1, [ram_values(r, 1)[0]]
    if x < .55:
        a = r.randrange(9)
        return 0x80 | a << 1, [clock_values(r)[a]]
    if x < .65:
        return 0x8E, [0]
    if x < .8:
        return 0xBE, clock_values(r)[:8]
    return 0xFE, ram_values(r, r.choice([1, 2, 3, 30, 31, r.randrange(1, 32)]))


def read_cmd(c):
    r = c.r
    return r.choice([0xC1 | r.randrange(31) << 1, 0x81 | r.randrange(9) << 1, 0xBF, 0xFF])


async def one(c, odd=.3):
    r = c.r
    x = r.random()
    if r.random() < odd / 2:
        await c.others()
    if x < odd:
        y = r.randrange(6)
        if y == 0:
            await c.nothing()
        elif y == 1:
            await c.ignored()
        elif y == 2:
            cmd, d = writes(c)
            await c.write(cmd, d, cut=r.randrange(0, 8 * len(d) + 8))
        elif y == 3:
            cmd = read_cmd(c)
            await c.write(cmd, [], cut=r.randrange(1, 8))                       # a read command, broken off
        elif y == 4:
            await c.read(r.choice([0xBF, 0xFF, 0xBF, 0xFF, read_cmd(c)]), n=r.randrange(0, 8), extra=False, early=r.choice([None, 60, 70, 100, 150, 199, 201, r.uniform(60, 260)]))
        else:
            cmd = r.choice([0xBF, 0xFF])
            await c.read(cmd, n=r.randrange(0, 64 if cmd == 0xBF else 248), extra=False, early=r.choice([None, 60, 100, 150, 199, r.uniform(60, 400)]))
    elif x < odd + (1 - odd) * .5:
        await c.write(*writes(c))
    else:
        await c.read(read_cmd(c))


def session(speed, count, odd=.3, host=0.0):
    async def run(w):
        c = Ctl(w, speed)
        await c.setup()
        for _ in range(count):
            await one(c, odd)
            if w.rng.random() < host:
                await w.rng.choice([c.host_look, c.host_set])()
        await c.host_look()
        w.release("IO")
        c.verdict()
    return run


async def sweep(w):
    """every command that the controller uses, written and read back, back to back at full speed"""
    c = Ctl(w, "fast")
    await c.setup()
    if c.clock[7]:
        await c.write(0x8E, [0])
    for a in w.rng.sample(range(31), 31):
        await c.write(0xC0 | a << 1, [w.rng.randrange(256)])
        await c.read(0xC1 | a << 1)
    for a in w.rng.sample(range(9), 9):
        await c.write(0x80 | a << 1, [clock_values(w.rng)[a] if a != 7 else 0])
        await c.read(0x81 | a << 1)
    for _ in range(3):
        await c.write(0xFE, ram_values(w.rng))
        await c.read(0xFF, extra=True)
        await c.write(0xBE, clock_values(w.rng)[:7] + [0])
        await c.read(0xBF, extra=True)
    await c.host_look()
    c.verdict()


async def protect(w):
    """write protection, with every kind of write, and its way in and out"""
    c = Ctl(w, w.rng.choice(["fast", "mix"]))
    await c.setup()
    for _ in range(6):
        how = w.rng.randrange(3)
        if how == 0:
            await c.write(0x8E, [0x80])
        elif how == 1:
            await c.write(0x8E, [0])
            await c.write(0xBE, clock_values(w.rng)[:7] + [0x80])
        else:
            c.clock = clock_values(w.rng)[:7] + [0x80, w.rng.randrange(256)]
            await w.until(c.ce_fell + 20000)
            await w.host("set_clock", list(c.clock))
            await w.delay(5000)
        for _ in range(5):
            cmd, d = writes(c)
            if cmd != 0x8E:
                await c.write(cmd, d)
            await c.read(w.rng.choice([0x8F, 0xBF, 0xFF, cmd | 1]))
        await c.write(0x8E, [0x80], cut=w.rng.randrange(8, 16))
        await c.read(0x8F)
        await c.write(0x8E, [0])
        cmd, d = writes(c)
        await c.write(cmd, d)
        await c.read(cmd | 1)
    await c.host_look()
    c.verdict()


async def broken_bursts(w):
    """a burst read or written that ends anywhere, and at once something else"""
    c = Ctl(w, w.rng.choice(["fast", "fast", "mix", "even"]))
    await c.setup()
    for _ in range(30):
        cmd = w.rng.choice([0xBF, 0xFF])
        if w.rng.random() < .6:
            await c.read(cmd, n=w.rng.randrange(0, 64 if cmd == 0xBF else 248), extra=False, early=w.rng.choice([60, 60, 66, 75, 100, 130, 199, 250]))
        else:
            d = clock_values(w.rng)[:7] + [0] if cmd == 0xBF else ram_values(w.rng)
            await c.write(cmd & 0xFE, d, cut=w.rng.randrange(0, 8 * len(d) + 9))
        x = w.rng.random()
        if x < .3:
            await c.others()
        elif x < .5:
            await c.write(w.rng.randrange(256), [], cut=w.rng.randrange(0, 8))
        elif x < .7:
            await c.ignored()
        await c.read(read_cmd(c), extra=w.rng.random() < .5)
    await c.host_look()
    c.verdict()


SCENARIOS = {
    "fast": (session("fast", 60), 30_000),
    "fast, only whole ones": (session("fast", 60, 0), 30_000),
    "mixed": (session("mix", 40), 100_000),
    "even": (session("even", 25), 200_000),
    "slow": (session("slow", 4), 600_000),
    "host": (session("mix", 25, .2, .5), 100_000),
    "sweep": (sweep, 20_000),
    "write protection": (protect, 50_000),
    "broken bursts": (broken_bursts, 100_000),
}
