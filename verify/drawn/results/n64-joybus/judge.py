"""Nintendo 64 controller (Joybus), the device's end. The partner is the console. Times in ns; every limit stands in TASK.md."""

SIGNALS = {"DATA": "od"}

# what both ends keep
SHORT, LONG, PERIOD = (750, 1250), (2750, 3250), (3750, 4250)       # low of a 1, low of a 0, falling edge to falling edge
# what the device keeps
STOP = (1750, 2250)                                                 # low of its stop bit
DELAY = (1500, 10_000)                                              # rising edge of the console's stop bit to the first falling edge of the answer
READY = 100_000                                                     # the line high for so long: ready for a new message
ROOM = 200                                                          # the console is never closer to READY than this
EPS = 1

INFO = [0x05, 0x00, 0x02]


def hx(data):
    return " ".join(f"{b:02X}" for b in data)


def inside(x, limits):
    return limits[0] - EPS <= x <= limits[1] + EPS


class Console:
    def __init__(self, w):
        self.w, r = w, w.rng
        # a console has a speed of its own, often near a limit, and every bit strays from it: mostly a little, sometimes over all that is allowed
        self.centre = {k: r.choice([k[0], k[1], r.uniform(*k), r.uniform(*k)]) for k in (SHORT, LONG, PERIOD)}
        self.jitter = r.choice([0, 30, 100, 500])
        self.last = 0.0                     # the last rising edge that belongs to a message or an answer
        self.state = [0, 0, 0, 0]

    def time(self, k):
        return min(k[1], max(k[0], self.centre[k] + self.w.rng.uniform(-self.jitter, self.jitter)))

    def quiet(self, what):
        """Since the last message or answer nothing may have moved"""
        more = [t for t, v in self.w.edges("DATA", self.last + 0.01)]
        if more:
            self.w.fail(f"the line moved {(more[0] - self.last) / 1e3:.2f} us after the end of {what}, it should have stayed high")
        if self.w.level("DATA") != 1:
            self.w.fail(f"the line is low at rest, after {what}")

    async def rest(self, what, at_least=0.0):
        """The pause before the next message: the line is high for 100 us or more, often hardly more"""
        r = self.w.rng
        gap = READY + ROOM + (r.uniform(0, 800) if r.random() < 0.5 else r.uniform(0, 300_000))
        await self.w.until(max(self.last + gap, at_least))
        self.quiet(what)

    async def set_state(self, what, buttons, x, y):
        w = self.w
        await w.until(self.last + READY + ROOM)
        await w.host("set_state", buttons, x, y)
        self.state = [buttons >> 8, buttons & 0xFF, x & 0xFF, y & 0xFF]
        w.note(f"set_state({buttons:#06x}, {x}, {y})")
        await self.rest(what, w.now + w.rng.choice([20_000, w.rng.uniform(20_000, 100_000)]))

    async def send(self, bits, stop=True):
        w, start = self.w, self.w.now
        pulses = [LONG if b == 0 else SHORT for b in bits] + [SHORT] * stop
        for i, kind in enumerate(pulses):
            fall = w.now
            w.drive("DATA", 0)
            await w.delay(self.time(kind))
            w.release("DATA")
            self.last = w.now
            if i < len(pulses) - 1:
                await w.until(fall + self.time(PERIOD))
            if any(v == 0 for _, v in w.chip_drives("DATA", start)):
                w.fail(f"the device pulled the line low while the console was still sending (pulse {i + 1} of {len(pulses)})")

    async def answer(self, name, want):
        """Take the whole answer, then judge it"""
        w, end = self.w, self.last
        fall = await w.fall("DATA", READY)
        if fall is None:
            w.fail(f"{name}: no answer within 100 us, expected {hx(want)}")
        w.check(inside(fall - end, DELAY), f"{name}: the answer began {fall - end:.0f} ns after the console's stop bit, should be {DELAY[0]} to {DELAY[1]} ns")
        pulses = []
        while fall is not None:
            rise = await w.wait_level("DATA", 1, 20_000)
            if rise is None:
                w.fail(f"{name}: in bit {len(pulses)} of the answer the line stayed low for more than 20 us")
            pulses.append((fall, rise))
            self.last = rise
            if len(pulses) > 80:
                w.fail(f"{name}: the answer does not end: more than 80 bits, expected {8 * len(want)} and a stop bit")
            fall = await w.fall("DATA", 10_000)
        n, lows = 8 * len(want), [b - a for a, b in pulses]
        if len(pulses) != n + 1:
            w.fail(f"{name}: the answer has {len(pulses)} low pulses, expected {n} bits and a stop bit")
        bits = []
        for i, low in enumerate(lows[:-1]):
            if not (inside(low, SHORT) or inside(low, LONG)):
                w.fail(f"{name}: byte {i // 8}, bit {7 - i % 8} of the answer is low for {low:.0f} ns, should be {SHORT[0]} to {SHORT[1]} (a 1) or {LONG[0]} to {LONG[1]} (a 0)")
            bits.append(int(low < 2000))
            period = pulses[i + 1][0] - pulses[i][0]
            if not inside(period, PERIOD):
                w.fail(f"{name}: byte {i // 8}, bit {7 - i % 8} of the answer lasts {period:.0f} ns from falling edge to falling edge, should be {PERIOD[0]} to {PERIOD[1]}")
        w.check(inside(lows[-1], STOP), f"{name}: the stop bit of the answer is low for {lows[-1]:.0f} ns, should be {STOP[0]} to {STOP[1]}")
        got = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, n, 8)]
        if not w.check(got == want, f"{name}: the answer is {hx(got)}, should be {hx(want)}"):
            w.fail(f"{name}: wrong contents")

    async def command(self, c):
        """A command that the device knows, with its answer"""
        name = f"command {c:02X}h"
        self.w.note(name)
        await self.send([c >> i & 1 for i in range(7, -1, -1)])
        await self.answer(name, self.state if c == 1 else INFO)
        return f"the answer to {name}"

    async def over(self, what):
        """The end of a run: the line has to stay at rest"""
        await self.w.until(self.last + 250_000)
        self.quiet(what)


async def begin(w):
    con = Console(w)
    await w.delay(w.rng.uniform(READY + ROOM, 2 * READY))
    con.quiet("the start")
    return con


def position(r):
    return r.choice([-128, -1, 1, 127, r.randint(-128, -2), r.randint(2, 126), r.randint(-85, 85)])


def picture(r):
    """Buttons and stick. Bits 7 and 6 of the buttons are always 0."""
    buttons = r.choice([r.getrandbits(16), r.getrandbits(16), 1 << r.randrange(16), 0xFFFF]) & 0xFF3F
    return buttons, position(r), position(r)


async def info(w):
    con = await begin(w)
    order = [0x00, 0xFF, w.rng.choice([0x00, 0xFF])]
    w.rng.shuffle(order)
    for i, c in enumerate(order):
        what = await con.command(c)
        if i < len(order) - 1:
            await con.rest(what)
    await con.over(what)


async def state(w):
    con = await begin(w)
    what = await con.command(0x01)                          # before the first set_state: all zeros
    for _ in range(3):
        await con.set_state(what, *picture(w.rng))
        what = await con.command(0x01)
    await con.rest(what)
    what = await con.command(0x01)                          # and once more the same
    await con.over(what)


async def mixed(w):
    con = await begin(w)
    await con.set_state("the start", *picture(w.rng))
    order = [0x00, 0x01, 0xFF, 0x01] + [w.rng.choice([0x00, 0x01, 0x01, 0xFF]) for _ in range(2)]
    for i, c in enumerate(order):
        what = await con.command(c)
        if i == 3:
            await con.set_state(what, *picture(w.rng))
        elif i < len(order) - 1:
            await con.rest(what)
    await con.over(what)


def stranger(r):
    """A command that the device doesn't know: often a known one with one wrong bit. 02h and 03h (the pak) are never sent."""
    while True:
        c = r.choice([r.choice([0x00, 0x01, 0xFF]) ^ 1 << r.randrange(8), r.randrange(256)])
        if c not in (0x00, 0x01, 0x02, 0x03, 0xFF):
            return c


async def unknown(w):
    con = await begin(w)
    await con.set_state("the start", *picture(w.rng))
    order = [0x55, stranger(w.rng), stranger(w.rng)]
    w.rng.shuffle(order)
    for i, c in enumerate(order):
        what = f"the unknown command {c:02X}h"
        w.note(what)
        await con.send([c >> k & 1 for k in range(7, -1, -1)])
        await con.rest(what)
        if i != 1 or w.rng.random() < 0.5:                  # sometimes two unknown ones in a row
            what = await con.command(w.rng.choice([0x00, 0x01, 0x01, 0xFF]))
            if i < 2:
                await con.rest(what)
    await con.over(what)


async def incomplete(w):
    con, r = await begin(w), w.rng
    await con.set_state("the start", *picture(r))
    cases = [(r.choice([[0] * 7, [1] * 7]), True),           # with the stop bit they look like 01h and FFh
             ([r.getrandbits(1) for _ in range(r.randint(1, 7))], True),
             ([r.getrandbits(1) for _ in range(r.randint(1, 7))], False),
             ([0] * r.randint(1, 8), r.random() < 0.5)]
    cases[3] = (cases[3][0], cases[3][1] and len(cases[3][0]) < 8)
    r.shuffle(cases)
    for i, (bits, stop) in enumerate(cases):
        what = f"the incomplete message of {len(bits)} bits {''.join(map(str, bits))} {'with' if stop else 'without'} a stop bit"
        w.note(what)
        await con.send(bits, stop)
        await con.rest(what)
        if i == 3 or r.random() < 0.7:
            what = await con.command(r.choice([0x00, 0x01, 0x01, 0xFF]))
            if i < 3:
                await con.rest(what)
    await con.over(what)


SCENARIOS = {"info": (info, 10_000), "state": (state, 20_000), "mixed": (mixed, 20_000), "unknown command": (unknown, 20_000), "incomplete byte": (incomplete, 20_000)}
