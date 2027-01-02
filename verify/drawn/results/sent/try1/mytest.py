"""My own judge for the SENT receiver, written from TASK.md.   python bench.py mytest.py solution.py --runs 20"""
SIGNALS = {"SENT": "in"}
IDLE = {"SENT": 1}
POLY = 0b11101


def crc(data):
    c = 5
    for n in list(data) + [0]:
        for i in (3, 2, 1, 0):
            c = 2 * c + (n >> i & 1)
            if c >= 16:
                c ^= POLY
    return c


assert crc([1, 10, 7, 9, 12, 2]) == 14 and crc([5, 3, 14] * 2) == 15 and crc([0] * 6) == 5


class Model:
    """What the page says about a row of pulse lengths (ns)"""
    def __init__(self):
        self.cal = self.before = None
        self.nibbles = None             # None: a calibration pulse is due
        self.count = 0

    def pulse(self, ns):
        """the message that ends with this pulse, or None"""
        if 134_290 <= ns <= 201_710:
            ok = self.before is None or abs(ns - self.before) * 64 <= self.before
            self.before = self.cal = ns
            self.nibbles = [] if ok else None
            return None
        assert ns < 122_510 or ns > 209_990, ns
        if self.nibbles is None:
            return None
        ticks = round(ns * 56 / self.cal)
        if not 12 <= ticks <= 27:
            self.nibbles = None
            return None
        self.nibbles.append(ticks - 12)
        if len(self.nibbles) < 8:
            return None
        s, *d, c = self.nibbles
        self.nibbles = None
        self.count += 1
        if crc(d) != c:
            return None
        return s, d[0] << 8 | d[1] << 4 | d[2], d[5] << 8 | d[4] << 4 | d[3]


class Sender:
    def __init__(self, w, tick=None, drift=0.014, jitter=100.0):
        self.w, self.r = w, w.rng
        self.cal = 56 * (tick or self.r.choice([2400, 3600, self.r.uniform(2400, 3600)]))
        self.drift, self.jitter = drift, jitter
        self.model = Model()
        self.waiting, self.sent, self.dropped = [], 0, 0      # waiting: (time complete, message)
        self.tick = self.cal / 56
        self.t = None                   # time of the last falling edge
        self.first = True
        self.low = None                 # None: random from pulse to pulse

    def j(self):
        return self.r.choice([-1, 1, self.r.uniform(-1, 1)]) * self.jitter

    async def start(self):
        await self.w.delay(self.r.choice([10, self.r.uniform(0, 3e6)]))
        self.w.drive("SENT", 0)
        self.t = self.w.now

    async def raw(self, ns, tick=None):
        """one pulse of this length; it ends with a falling edge"""
        tick = tick or self.cal / 56
        low = (self.low or self.r.choice([4, 6, self.r.uniform(4, 6)])) * tick
        await self.w.until(self.t + low)
        self.w.drive("SENT", 1)
        await self.w.until(self.t + ns)
        self.w.drive("SENT", 0)
        now = self.w.now
        m = self.model.pulse(now - self.t)
        self.t = now
        if m is not None:
            self.waiting.append((now, m))
            self.sent += 1

    async def stop(self):
        """the wire goes high and stays there"""
        await self.w.until(self.t + 5 * self.cal / 56)
        self.w.drive("SENT", 1)

    async def calibrate(self, change=None):
        """change: relative to the calibration pulse before; None: drift"""
        if change is None:
            change = self.r.choice([-1, 1, self.r.uniform(-1, 1)]) * self.drift
        new = self.cal * (1 + change)
        if not 134_400 <= new <= 201_600:
            new = self.cal * (1 - change)
        if not 134_400 <= new <= 201_600:       # a big jump that fits in neither direction
            new = 134_400 if self.cal > 160_000 else 201_600
        self.cal = new
        self.tick = (new + self.j()) / 56      # the calibration pulse itself is up to 0.1 us off
        await self.raw(new)

    async def ticks(self, n):
        await self.raw(n * self.tick + self.j(), self.tick)

    def contents(self):
        r = self.r
        k = r.randrange(8)
        d = [0] * 6 if k == 0 else [15] * 6 if k == 1 else [r.randrange(16) for _ in range(6)]
        return [r.randrange(16)] + d + [crc(d)]

    async def message(self, change=None, nibbles=None):
        await self.calibrate(change)
        for n in nibbles or self.contents():
            await self.ticks(12 + n)

    async def pause(self, ns=None):
        r = self.r
        ns = ns or r.choice([r.uniform(210_000, 260_000), r.uniform(210_000, 2e6), r.uniform(480_000, 560_000), r.uniform(2e6, 9e6),
                             65536 / 0.06 * r.randrange(1, 5) + r.uniform(-5_000, 210_000)])       # a 16-bit counter comes round
        await self.raw(ns)

    async def bad(self):
        """one pulse that is no nibble"""
        r = self.r
        k = r.randrange(4)
        if k == 0:
            await self.ticks(r.choice([8, 9, 10, 11, 11]))
        elif k == 1:
            await self.ticks(r.choice([28, 28, 29, r.randint(28, min(50, int(122_300 / self.tick)))]))
        elif k == 2:
            await self.ticks(min(50, int(122_300 / self.tick)))
        else:
            await self.pause()

    async def damaged(self):
        """a message that is dropped, in one of all ways"""
        r, n = self.r, self.contents()
        k = r.randrange(6)
        if k == 0:
            n[7] ^= r.randrange(1, 16)
            await self.message(nibbles=n)
        elif k == 1:                    # a data nibble is wrong
            n[r.randrange(1, 7)] ^= 1 << r.randrange(4)
            await self.message(nibbles=n)
        elif k in (2, 3):               # a bad pulse in the place of a nibble, or one too many
            at = r.randrange(8)
            await self.calibrate()
            for i, v in enumerate(n):
                if i == at:
                    await self.bad()
                    if k == 2:
                        continue
                await self.ticks(12 + v)
        elif k == 4:                    # broken off: the next calibration pulse comes early
            await self.calibrate()
            for v in n[:r.randrange(8)]:
                await self.ticks(12 + v)
        else:                           # the clock jumps
            await self.message(r.choice([-1, 1]) * r.choice([0.0172, 0.0172, r.uniform(0.0172, 0.3)]))

    async def fetch(self):
        """one get_message, checked"""
        w = self.w
        t0 = w.now
        due = [m for t, m in self.waiting if t + 1e6 <= t0]
        got = await w.host("get_message")
        w.check(w.now - t0 <= 2e6, "command took too long")
        if got is None:
            w.check(not due, f"got None, {due[:1]} is ready")
            return False
        if not self.waiting:
            w.fail(f"got {got}, nothing was sent")
        w.check(type(got) is tuple and got == self.waiting[0][1], f"got {got}, should be {self.waiting[0]}")
        self.waiting.pop(0)
        return True

    async def finish(self):
        await self.stop()
        await self.w.delay(1e6)
        while self.waiting:
            if not await self.fetch():
                return
        await self.fetch()
        await self.w.delay(3e6)
        await self.fetch()

    def poll(self, lo=0, hi=0):
        self.on = True

        async def run():
            while self.on:
                await self.fetch()
                await self.w.delay(self.r.uniform(lo, hi) + 1)
        return self.w.start(run())

    async def end(self, task):
        self.on = False
        await task
        await self.finish()


async def room(s):
    """never more than 16 waiting"""
    while len(s.waiting) >= 15:
        await s.raw(300_000)


async def good(w):
    s = Sender(w)
    await s.start()
    for _ in range(15):
        await s.message()
    w.check(s.sent == 15, "the test itself")
    await s.finish()


def steady(tick, nibble):
    async def f(w):                     # shortest and longest, one after another, while the host asks without a break
        s = Sender(w, tick=tick, drift=0)
        await s.start()
        t = s.poll()
        d = [nibble] * 6
        for _ in range(25):
            await s.message(nibbles=[nibble] + d + [crc(d)])
        w.check(s.sent == 25, "the test itself")
        await s.end(t)
    return f


async def sixteen(w):
    s = Sender(w)
    await s.start()
    for _ in range(3):                  # also over the end of any ring
        while len(s.waiting) < 16:
            if s.r.random() < 0.3:
                await s.damaged()
            else:
                await s.message()
        await s.raw(1_300_000)
        for _ in range(16):
            await s.fetch()
        await s.fetch()
        await s.raw(2_500_000)
    await s.finish()


async def drift(w):                     # through the whole range and back
    s = Sender(w, tick=2400)
    await s.start()
    t = s.poll(0, 2e5)
    for sign in (1, -1):
        for _ in range(28):
            await s.message(sign * 0.014)
    await s.end(t)
    w.check(s.sent == 56, "the test itself")


async def mixed(w):
    s = Sender(w)
    await s.start()
    t = s.poll(0, s.r.choice([1, 1e5, 2e6]))
    for _ in range(40):
        await room(s)
        k = s.r.random()
        if k < 0.45:
            await s.message()
        elif k < 0.9:
            await s.damaged()
        elif k < 0.95:
            await s.bad()
        else:
            await s.pause()
    await s.end(t)


async def same(w):                      # the same contents again and again, pauses between, one message damaged
    s = Sender(w)
    await s.start()
    n = s.contents()
    for i in range(12):
        await s.message(nibbles=n)
        if i % 3 == 0:
            await s.pause()
        if i % 4 == 0:
            await s.damaged()
    await s.finish()


async def jumps(w):                     # rule 4 only
    s = Sender(w, tick=w.rng.choice([2400, 2450, 3000, 3600]))
    await s.start()
    t = s.poll(0, 1e5)
    for _ in range(12):
        sign = s.r.choice([-1, 1])
        k = s.r.randrange(5)
        if k == 0:                      # jumps and stays
            await s.message(sign * 0.0172)
            await s.message(0)
        elif k == 1:                    # one is off
            old = s.cal
            await s.message(sign * 0.0172)
            await s.message(old / s.cal - 1)
        elif k == 2:                    # the one before belongs to a message that was dropped or broken off, or stands alone
            await s.calibrate(sign * 0.3)
            if s.r.random() < 0.5:
                await s.bad()
            await s.message(s.r.choice([0.014, -0.014]))
        elif k == 3:
            await s.calibrate(sign * 0.0172)
            await s.pause()
            await s.message(s.r.choice([0.014, -0.014, 0.0172, -0.0172]))
        else:
            await s.message(sign * 0.014)
    await s.end(t)


async def resync(w):                    # starts in the middle of a message; nibbles without a calibration pulse
    s = Sender(w)
    await s.start()
    for n in s.contents()[s.r.randrange(8):]:
        await s.ticks(12 + n)
    await s.message()
    for n in s.contents():
        await s.ticks(12 + n)
    await s.message()
    await s.pause()
    for n in s.contents():
        await s.ticks(12 + n)
    await s.message()
    w.check(s.sent == 3, "the test itself")
    await s.finish()


async def stops(w):                     # the sender stops right after a message, and the message is there 1 ms later
    s = Sender(w)
    await s.fetch()
    await s.start()
    for _ in range(4):
        await s.message()
        await s.stop()
        end = s.t
        await w.until(end + 1e6)
        w.check(await s.fetch(), "nothing there 1 ms after the message")
        await s.raw(w.now - end + s.r.uniform(1e4, 3e6))
    await s.finish()


async def pauses(w):                    # every length of pause before, in and after messages
    s = Sender(w)
    await s.start()
    t = s.poll(0, 1e6)
    for _ in range(10):
        await s.pause()
        await s.message()
        await s.calibrate()
        n = s.contents()
        k = s.r.randrange(8)
        for v in n[:k]:
            await s.ticks(12 + v)
        await s.pause()
        for v in n[k:]:
            await s.ticks(12 + v)
    await s.end(t)


async def flag(w):                      # pauses that end just when a 0.5 ms timeout in the chip runs out (here: 30,840 clocks high)
    s = Sender(w, jitter=0)
    await s.start()
    t = s.poll(0, 1e5)
    for _ in range(40):
        low = s.r.uniform(4, 6) * s.cal / 56
        s.low = low / (s.cal / 56)
        await s.raw(low + 514_000 + s.r.uniform(-250, 250))
        s.low = None
        await s.message()
    w.check(s.sent == 40, "the test itself")
    await s.end(t)


async def wraps(w):                     # pauses that look like a calibration pulse if a 16-bit counter of clocks comes round
    s = Sender(w)
    await s.start()
    t = s.poll(0, 1e6)
    for k in (1, 1, 1, 2, 2, 3, 4, 8):
        await s.message(0)
        await s.raw(k * 65536 / 0.06 + s.cal)
        for n in s.contents():
            await s.ticks(12 + n)
    w.check(s.sent == 8, "the test itself")
    await s.end(t)


async def ontop(w):                     # harsher than the page: 0.1 us of error on top of 1.40 % and 1.72 %
    s = Sender(w, tick=2410)
    await s.start()
    t = s.poll(0, 1e5)
    for _ in range(25):
        down = s.cal > 136_000
        x = s.cal
        await s.message((-1 if down else 1) * (0.014 + 90 / x))
        x = s.cal
        await s.message((1 if s.cal < 140_000 else -1) * (0.0172 - 90 / x))
    w.check(s.sent == 25, "the test itself")
    await s.end(t)


async def border(w):                    # 11 and 28 ticks, with a CRC that fits what a careless receiver makes of them (the status has none at all)
    s = Sender(w)
    await s.start()
    t = s.poll(0, 1e5)
    for i in range(24):
        at = s.r.choice([0, s.r.randrange(8)])
        n = s.contents()
        wrong, as_if = s.r.choice([(16, 0), (16, 15), (-1, 15), (-1, 0)])
        if at < 7:
            n[at] = as_if
            n[7] = crc(n[1:7])
        else:
            while crc(n[1:7]) != as_if:
                n[1:7] = [s.r.randrange(16) for _ in range(6)]
        n[at] = wrong
        await s.message(nibbles=n)
        n = [s.r.choice([0, 15]) for _ in range(7)]
        await s.message(nibbles=n + [crc(n[1:])])
    w.check(s.sent == 24, "the test itself")
    await s.end(t)


SCENARIOS = {
    "good": (good, 40_000),
    "fastest, shortest": (steady(2400, 0), 40_000),
    "fastest, longest": (steady(2400, 15), 60_000),
    "slowest, shortest": (steady(3600, 0), 60_000),
    "slowest, longest": (steady(3600, 15), 60_000),
    "sixteen": (sixteen, 120_000),
    "drift": (drift, 100_000),
    "mixed": (mixed, 400_000),
    "same": (same, 150_000),
    "jumps": (jumps, 250_000),
    "resync": (resync, 60_000),
    "stops": (stops, 60_000),
    "pauses": (pauses, 300_000),
    "flag": (flag, 200_000),
    "wraps": (wraps, 200_000),
    "ontop": (ontop, 100_000),
    "border": (border, 120_000),
}
