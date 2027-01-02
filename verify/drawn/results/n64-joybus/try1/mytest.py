"""Strict judge for TASK.md: a console, with the limits of the page on both sides."""
SIGNALS = {"DATA": "od"}
US = 1000.0


class Console:
    """style: how the partner picks its times. 'any', 'fast', 'slow', 'nominal', 'lowshort', 'lowlong' or 'edge' (each time at one of its limits)"""

    def __init__(self, w, style=None):
        self.w = w
        self.style = style or w.rng.choice(["any", "any", "fast", "slow", "nominal", "lowshort", "lowlong", "edge"])
        self.state = (0, 0, 0, 0)
        self.seen = 0                           # edges checked so far
        self.last = 0.0                         # last edge on the wire
        w.note(f"style {self.style}")

    def low(self, mid):
        r, s = self.w.rng, self.style
        d = {"fast": -250, "lowshort": -250, "slow": 250, "lowlong": 250, "nominal": 0}.get(s)
        return mid + (r.choice([-250, 250]) if s == "edge" else r.uniform(-250, 250) if d is None else d)

    def period(self):
        r, s = self.w.rng, self.style
        d = {"fast": -250, "lowlong": -250, "slow": 250, "lowshort": 250, "nominal": 0}.get(s)
        return 4000 + (r.choice([-250, 250]) if s == "edge" else r.uniform(-250, 250) if d is None else d)

    async def pulses(self, lows):
        """gives the time of the last rising edge"""
        w = self.w
        t = w.now
        for i, mid in enumerate(lows):
            await w.until(t)
            w.drive("DATA", 0)
            await w.until(t + self.low(mid))
            w.release("DATA")
            self.last = w.now
            t += self.period()
        return self.last

    async def rest(self, ns=None):
        """wait until the line has been high for a pause, mostly the shortest allowed"""
        w = self.w
        if ns is None:
            ns = w.rng.choice([100_200, 100_200, 100_200, w.rng.uniform(100_200, 130_000), w.rng.uniform(100_200, 900_000)])
        await w.until(max(w.now, self.last + ns))
        self.quiet()

    def quiet(self):
        """the chip must not have touched the line since the last edge that belongs here"""
        w = self.w
        w.check(w.level("DATA") == 1, "the line is low at rest")
        late = [e for e in w.chip_drives("DATA", self.last + 1) if e[1] is not None]
        w.check(not late, f"the chip pulls the line at rest: {late[:3]}")

    def expected(self, c):
        return {0: (5, 0, 2), 0xFF: (5, 0, 2), 1: self.state}.get(c)

    async def message(self, c):
        w = self.w
        start = w.now
        lows = [1000 if c >> i & 1 else 3000 for i in range(7, -1, -1)] + [1000]
        rise = await self.pulses(lows)
        w.check(not [e for e in w.chip_drives("DATA", start) if e[1] is not None], "the chip pulls during the message")
        want = self.expected(c)
        if want is None:
            return
        bits = "".join(f"{b:08b}" for b in want)
        fall = await w.fall("DATA", 10_001)
        if fall is None:
            w.fail(f"no answer to {c:#04x}")
        w.check(1500 <= fall - rise <= 10_000, f"answer after {fall - rise:.0f} ns")
        w.note(f"answer after {fall - rise:.0f}")
        for i, b in enumerate(bits + "s"):
            up = await w.rise("DATA", 5000)
            if up is None:
                w.fail(f"pulse {i} does not end")
            lo, hi = {"1": (750, 1250), "0": (2750, 3250), "s": (1750, 2250)}[b]
            w.check(lo <= up - fall <= hi, f"{c:#04x} pulse {i} should be {b}: low for {up - fall:.0f} ns")
            self.last = up
            if b != "s":
                nxt = await w.fall("DATA", 5000)
                if nxt is None:
                    w.fail(f"{c:#04x}: answer ends after {i + 1} pulses of {len(bits) + 1}")
                w.check(3750 <= nxt - fall <= 4250, f"bit {i} lasts {nxt - fall:.0f} ns")
                fall = nxt

    async def broken(self):
        w = self.w
        r = w.rng
        if r.random() < .5:
            lows = [r.choice([1000, 3000]) for _ in range(r.randint(1, 7))] + [1000]
        else:
            lows = [r.choice([1000, 3000]) for _ in range(r.randint(1, 8))]
        if r.random() < .3:
            lows = r.choice([[3000] * 7 + [1000], [3000] * 8, [1000] * 8, [1000], [3000], [3000] * 6 + [1000], [1000] * 7])
        await self.pulses(lows)

    async def set_state(self, buttons=None, x=None, y=None):
        w, r = self.w, w_rng(self.w)
        if buttons is None:
            buttons = r.choice([0, 0xFF3F, 0x1030, r.getrandbits(16) & 0xFF3F, r.getrandbits(16) & 0xFF3F, 1 << r.choice([0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14, 15])])
            x, y = (r.choice([-128, 127, -1, 0, 1, r.randint(-128, 127), r.randint(-128, 127)]) for _ in "xy")
        await w.until(max(w.now, self.last + 100_000))
        self.quiet()
        await w.host("set_state", buttons, x, y)
        self.state = (buttons >> 8, buttons & 255, x & 255, y & 255)
        await w.delay(r.choice([20_000, 20_000, r.uniform(20_000, 200_000)]))
        await self.rest(100_200)


def w_rng(w):
    return w.rng


async def first(w):                             # the first message after the start, without a host command
    c = Console(w)
    await w.delay(w.rng.choice([100_200, w.rng.uniform(100_200, 300_000)]))
    for cmd in w.rng.choice([[1, 0, 1], [0, 1], [0xFF, 1], [0x55, 1], [1, 1, 1]]):
        await c.message(cmd)
        await c.rest()


async def example(w):
    c = Console(w, "nominal")
    await w.delay(100_200)
    await c.set_state(0xA001, -10, 80)
    await c.message(1)
    await c.rest()
    for cmd in (0, 0xFF, 1):
        await c.message(cmd)
        await c.rest()


async def mix(w):                               # everything in a random order
    c = Console(w)
    await w.delay(100_200)
    for _ in range(14):
        k = w.rng.random()
        if k < .2:
            await c.set_state()
        elif k < .45:
            await c.broken()
            await c.rest()
        else:
            cmd = w.rng.choice([1, 1, 1, 0, 0xFF, 0x55, 0x80, 0x81, 0x7F, 0xFE, 0x04, 0x11, w.rng.choice([v for v in range(256) if v not in (2, 3)])])
            await c.message(cmd)
            await c.rest()


async def back_to_back(w):                      # shortest pauses only
    c = Console(w)
    await w.delay(100_200)
    await c.set_state()
    for _ in range(12):
        await c.message(w.rng.choice([1, 1, 0, 0xFF, 0x55]))
        await c.rest(100_200)


async def broken_then_good(w):
    c = Console(w)
    await w.delay(100_200)
    await c.set_state()
    for _ in range(5):
        for _ in range(w.rng.randint(1, 3)):
            await c.broken()
            await c.rest(100_200)
        await c.message(w.rng.choice([1, 1, 0, 0xFF]))
        await c.rest(100_200)


async def all_commands(w):                      # a stretch of 24 commands; 11 runs go through all of them
    c = Console(w)
    await w.delay(100_200)
    await c.set_state()
    a = w.rng.randrange(256)
    for v in range(a, a + 24):
        if v & 255 not in (2, 3):
            await c.message(v & 255)
            await c.rest(100_200)


async def states(w):                            # new values before every question, each asked for more than once
    c = Console(w)
    await w.delay(100_200)
    for _ in range(6):
        for _ in range(w.rng.choice([1, 1, 2])):
            await c.set_state()
        for _ in range(w.rng.choice([1, 2])):
            await c.message(1)
            await c.rest()


async def long_pause(w):
    c = Console(w)
    await w.delay(100_200)
    await c.set_state()
    for cmd in (1, 0x55, 0):
        await c.message(cmd)
        await c.rest(w.rng.uniform(3e6, 12e6))
    await c.broken()
    await c.rest(w.rng.uniform(1e6, 5e6))
    await c.message(1)
    await c.rest()


SCENARIOS = {"first": (first, 5_000), "example": (example, 5_000), "mix": (mix, 30_000), "back to back": (back_to_back, 10_000),
             "broken then good": (broken_then_good, 15_000), "all commands": (all_commands, 15_000), "states": (states, 20_000),
             "long pause": (long_pause, 50_000)}
