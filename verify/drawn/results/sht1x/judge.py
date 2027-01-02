"""Judge for the controller of a Sensirion SHT1x humidity sensor. The partner here is the sensor. Every limit stands in TASK.md."""

SIGNALS = {"SCK": "out", "DATA": "od"}

COMMAND = 0b00000101
US, MS = 1e3, 1e6
EPS = 0.5                                       # ns, for rounding only

# what the chip has to keep
SCK_MIN = 700                                   # SCK high, SCK low
SCK_HIGH_MAX = 1800
PERIOD = 1800, 2500                             # rising edge to rising edge within nine clocks
SETUP, HOLD = 100, 10                           # DATA before SCK's rising edge, after its falling edge
START_STEP = 250                                # transmission start: between an edge of DATA and the edges of SCK around it
PAUSE = 2 * MS                                  # the longest time without an edge inside an exchange
HOST = 5 * MS                                   # command -> first edge, last edge -> result
RESET_CLOCKS = 9, 64
# what the sensor keeps
VALID = 500                                     # DATA changes 0 to 500 ns after SCK's falling edge
MEASURE = 56 * MS, 80 * MS


def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1 ^ (0x31 if crc & 0x80 else 0)) & 0xFF
    return crc


def reverse(byte):
    return int(f"{byte:08b}"[::-1], 2)


def checksum(value):
    """The third byte, as it is sent, MSB first"""
    return reverse(crc8([COMMAND, value >> 8, value & 0xFF]))


def near(rng, low, high):
    """From low to high, often close to one of the two"""
    edge = (high - low) * 0.04
    return rng.choice([rng.uniform(low, low + edge), rng.uniform(high - edge, high), rng.uniform(low, high)])


def some_value(rng, other_than=None):
    while True:
        v = rng.choice([rng.randrange(4096)] * 6 + [0, 0xFFF, 1 << rng.randrange(12), 0xFFF ^ 1 << rng.randrange(12)])
        if v != other_than:
            return v


def wrong_answer(rng, value):
    """(value, checksum) as they arrive when something went wrong under way"""
    while True:
        sent, check = value, checksum(value)
        kind = rng.randrange(5)
        if kind == 0:
            check ^= 1 << rng.randrange(8)
        elif kind == 1:
            sent ^= 1 << rng.randrange(12)
        elif kind == 2:
            check = reverse(check)
        elif kind == 3:
            check = reverse(crc8([value >> 8, value & 0xFF]))
        else:
            check ^= rng.randrange(1, 256)
        if check != checksum(sent):
            return sent, check


class Sensor:
    def __init__(self, w):
        self.w = w
        self.rose = self.fell = None            # SCK's last edges
        self.starts = set()                     # times at which DATA may change while SCK is high
        self.judged = 0                         # changes of DATA by the chip that rules() has seen
        self.quiet_since = 0.0
        # each run has its own sensor: quick, slow, or different from bit to bit
        self.valid = w.rng.choice([(0, 40), (VALID - 40, VALID), (0, VALID), (0, VALID)])

    # ------------------------------------------------------------------------------------------ verdicts

    def rules(self):
        """Outside the transmission start the chip may change DATA only while SCK is low, away from its edges"""
        w = self.w
        changes, sck = w.chip_drives("DATA")[1:], w.edges("SCK")
        for t, v in changes[self.judged:]:
            if t in self.starts:
                continue
            what = "lets go of DATA" if v is None else "pulls DATA low"
            before = [e for e in sck if e[0] <= t][-1]
            after = [e for e in sck if e[0] > t][:1]
            if before[1] == 1:
                w.check(False, f"the chip {what} at {t / US:.3f} us while SCK is high; outside a transmission start it may do so only while SCK is low")
            elif before is not sck[0] and t - before[0] < HOLD - EPS:
                w.check(False, f"the chip {what} {t - before[0]:.0f} ns after SCK's falling edge at {before[0] / US:.3f} us, should be at least {HOLD} ns")
            elif after and after[0][0] - t < SETUP - EPS:
                w.check(False, f"the chip {what} {after[0][0] - t:.0f} ns before SCK's rising edge at {after[0][0] / US:.3f} us, should be at least {SETUP} ns")
        self.judged = len(changes)

    def fail(self, why):
        self.rules()
        self.w.fail(why)

    def at_least(self, what, got, least):
        self.w.check(got >= least - EPS, f"{what}: {got:.0f} ns, should be at least {least} ns")

    def pulls(self):
        """Does the chip pull DATA low now?"""
        return self.w.chip_drives("DATA")[-1][1] is not None

    def left_alone(self, what, since):
        """The chip has not pulled DATA low since that moment, not even for a short time while SCK was low"""
        low = [t for t, v in self.w.chip_drives("DATA") if v is not None and t > since]
        self.w.check(not low, f"{what}: the chip pulls DATA low at {low[0] / US if low else 0:.3f} us, should leave it alone")

    def at_rest(self, when):
        w = self.w
        w.check(w.level("SCK") == 0, f"{when}: SCK is high, should rest low")
        w.check(w.level("DATA") == 1, f"{when}: DATA is low, should rest high")

    def quiet(self, when):
        """Nothing has moved since the last exchange"""
        w, since = self.w, self.quiet_since
        sck = [e for e in w.edges("SCK")[1:] if e[0] > since]
        data = [e for e in w.chip_drives("DATA")[1:] if e[0] > since]
        w.check(not sck, f"{when}: SCK moved at {sck[0][0] / US if sck else 0:.3f} us, should be still")
        w.check(not data, f"{when}: the chip moved DATA at {data[0][0] / US if data else 0:.3f} us, should leave it alone")
        self.at_rest(when)

    # ------------------------------------------------------------------------------------------ the wires

    def put(self, level):
        """The sensor's side of DATA, some time after the falling edge of SCK that has just been"""
        async def later(ns):
            await self.w.delay(ns)
            self.w.drive("DATA", level)
        self.w.start(later(near(self.w.rng, *self.valid)))

    async def clock(self, what, first=False, timeout=PAUSE):
        """One clock. Gives the level of DATA at the rising edge, and whether the chip pulled it low then"""
        w = self.w
        r = await w.rise("SCK", timeout)
        if r is None:
            self.fail(f"{what}: no rising edge of SCK for {timeout / MS:g} ms")
        level, pulled = w.level("DATA"), self.pulls()
        self.at_least(f"{what}: SCK low before it", r - self.fell, SCK_MIN)
        if not first:
            p = r - self.rose
            w.check(PERIOD[0] - EPS <= p <= PERIOD[1] + EPS, f"{what}: {p:.0f} ns since the last rising edge of SCK, should be {PERIOD[0]} to {PERIOD[1]} ns")
        f = await w.fall("SCK", PAUSE)
        if f is None:
            self.fail(f"{what}: SCK stays high for {PAUSE / MS:g} ms")
        w.check(SCK_MIN - EPS <= f - r <= SCK_HIGH_MAX + EPS, f"{what}: SCK high for {f - r:.0f} ns, should be {SCK_MIN} to {SCK_HIGH_MAX} ns")
        self.rose, self.fell = r, f
        return level, pulled

    async def start(self, what, timeout, reset=False):
        """A transmission start; for a connection reset the clocks with DATA high come before it. Gives their number."""
        w, clocks = self.w, 0
        while True:
            r1 = await w.rise("SCK", timeout if clocks == 0 else PAUSE)
            if r1 is None:
                self.fail(f"{what}: no rising edge of SCK for {(timeout if clocks == 0 else PAUSE) / MS:g} ms" + (f" after {clocks} clocks" if reset else ""))
            if self.fell is not None:
                self.at_least(f"{what}: SCK low before its rising edge", r1 - self.fell, SCK_MIN)
            if w.level("DATA") == 0:
                self.fail(f"{what}: DATA is low at SCK's rising edge, should be high")
            self.left_alone(f"{what}, before SCK's rising edge", self.fell or 0)
            e = await w.edge(["SCK", "DATA"], "any", PAUSE)
            if e is None:
                self.fail(f"{what}: SCK is high and nothing happens for {PAUSE / MS:g} ms")
            if e[0] == "DATA":
                d1 = e[1]
                break
            if not reset:
                self.fail(f"{what}: a clock on SCK with DATA high, should be a transmission start (DATA falls while SCK is high)")
            high = e[1] - r1
            w.check(SCK_MIN - EPS <= high <= SCK_HIGH_MAX + EPS, f"{what}, clock {clocks + 1}: SCK high for {high:.0f} ns, should be {SCK_MIN} to {SCK_HIGH_MAX} ns")
            if clocks:
                p = r1 - self.rose
                w.check(PERIOD[0] - EPS <= p <= PERIOD[1] + EPS,
                        f"{what}, clock {clocks + 1}: {p:.0f} ns since the last rising edge of SCK, should be {PERIOD[0]} to {PERIOD[1]} ns")
            self.rose, self.fell = r1, e[1]
            clocks += 1
            if clocks > RESET_CLOCKS[1]:
                self.fail(f"{what}: more than {RESET_CLOCKS[1]} clocks and no transmission start")
        self.starts.add(d1)
        self.at_least(f"{what}: from SCK's first rising edge to DATA's falling edge", d1 - r1, START_STEP)

        async def next_edge(name, level, story):
            e = await w.edge(["SCK", "DATA"], "any", PAUSE)
            if e is None:
                self.fail(f"{what}: nothing for {PAUSE / MS:g} ms, should be: {story}")
            if e[0] != name or w.level(name) != level:
                self.fail(f"{what}: {e[0]} goes {'high' if w.level(e[0]) else 'low'}, should be: {story}")
            return e[1]
        f1 = await next_edge("SCK", 0, "SCK falls while DATA is low")
        self.at_least(f"{what}: from DATA's falling edge to SCK's falling edge", f1 - d1, START_STEP)
        self.at_least(f"{what}: first high time of SCK", f1 - r1, SCK_MIN)
        r2 = await next_edge("SCK", 1, "SCK rises while DATA is still low")
        self.at_least(f"{what}: low time of SCK", r2 - f1, SCK_MIN)
        d2 = await next_edge("DATA", 1, "DATA rises while SCK is high")
        self.starts.add(d2)
        self.at_least(f"{what}: from SCK's second rising edge to DATA's rising edge", d2 - r2, START_STEP)
        f2 = await next_edge("SCK", 0, "SCK falls while DATA is high")
        self.at_least(f"{what}: from DATA's rising edge to SCK's falling edge", f2 - d2, START_STEP)
        self.at_least(f"{what}: second high time of SCK", f2 - r2, SCK_MIN)
        self.rose, self.fell = r2, f2
        return clocks

    async def command(self, answer, timeout):
        """Transmission start and command byte, up to the end of the ninth clock"""
        await self.start("transmission start", timeout)
        byte = 0
        for i in range(8):
            level, _ = await self.clock(f"command, bit {i + 1}", first=i == 0)
            byte = byte << 1 | level
        if byte != COMMAND:
            self.fail(f"the command byte is {byte:08b}, should be {COMMAND:08b}")
        if answer:
            self.put(0)
        began = self.fell
        _, pulled = await self.clock("command, acknowledge clock")
        self.w.check(not pulled, "command, acknowledge clock: the chip pulls DATA low, should leave it to the sensor")
        self.left_alone("command, acknowledge clock", began)
        if answer:
            self.put(1)

    async def byte(self, name, value, ack, timeout=PAUSE):
        """The sensor sends a byte. Its first bit is on the wire, or about to be"""
        w = self.w
        for i in range(8):
            began = self.fell
            await self.clock(f"{name}, bit {i + 1}", first=i == 0, timeout=timeout if i == 0 else PAUSE)
            low = [t for t, v in w.chip_drives("DATA") if v is not None and began < t <= self.fell]
            w.check(not low and not self.pulls(), f"{name}, bit {i + 1}: the chip pulls DATA low, should leave it to the sensor")
            self.put(1 if i == 7 else value >> 6 - i & 1)
        began = self.fell
        _, pulled = await self.clock(f"{name}, acknowledge clock")
        if ack and not pulled:
            self.fail(f"{name}: no acknowledge, the chip should pull DATA low for the ninth clock")
        w.check(ack or not pulled, f"{name}: the chip acknowledges, should leave DATA high for the ninth clock to end the transmission")
        if not ack:
            self.left_alone(f"{name}, acknowledge clock", began)

    # ------------------------------------------------------------------------------------------ whole exchanges

    async def measurement(self, value, check, timeout=HOST):
        w = self.w
        await self.command(True, timeout)
        began, takes = self.fell, near(w.rng, *MEASURE)
        e = await w.edge("SCK", "any", began + takes - w.now)
        if e is not None:
            self.fail(f"SCK moves {(e - began) / US:.1f} us after the command, should be still until the sensor pulls DATA low (here after {takes / MS:.2f} ms)")
        low = [t for t, v in w.chip_drives("DATA") if v is not None and t > began]
        w.check(not low, "the chip pulls DATA low during the measurement, should leave it to the sensor")
        w.drive("DATA", 0)                      # ready; at the same time the first bit, which is always 0
        w.note(f"ready after {takes / MS:.2f} ms, sends {value:#06x} and {check:#04x}")
        await self.byte("first byte", value >> 8, True)
        self.put(value >> 7 & 1)
        await self.byte("second byte", value & 0xFF, True)
        self.put(check >> 7 & 1)
        await self.byte("checksum byte", check, False)
        self.quiet_since = self.fell

    async def no_answer(self, timeout=HOST):
        """Nobody acknowledges: a connection reset has to follow"""
        await self.command(False, timeout)
        n = await self.start("connection reset", PAUSE, reset=True)
        self.w.check(n >= RESET_CLOCKS[0], f"connection reset: {n} clocks with DATA high before the transmission start, should be at least {RESET_CLOCKS[0]}")
        self.quiet_since = self.fell

    def not_yet(self, task, which):
        """At the last edge of an exchange"""
        self.w.check(not task.done, f"{which} gave {task.result!r} before the last edge of SCK, should be after the exchange")

    async def result(self, task, want, which="measure"):
        w, end = self.w, self.quiet_since + HOST
        while not task.done and w.now < end:
            await w.delay(20 * US)
        if not task.done:
            self.fail(f"{which}: no result {HOST / MS:g} ms after the last edge of SCK, should be {want!r}")
        got = task.result
        w.check(type(got) is type(want) and got == want, f"{which} gives {got!r}, should be {want!r}")

    async def begin(self):
        self.at_rest("before the first command")
        await self.w.delay(self.w.rng.uniform(0, 300 * US))
        self.quiet("before the first command")

    async def finish(self):
        await self.w.delay(self.w.rng.uniform(50 * US, 500 * US))
        self.quiet("after the last command")
        self.rules()


async def series(w, exchanges):
    """Exchanges one after the other. The host gives its commands at once, or each some time after the last result."""
    s = Sensor(w)
    await s.begin()
    wants = [want for want, _ in exchanges]
    names = [f"measure, number {i + 1}" for i in range(len(wants))] if len(wants) > 1 else ["measure"]
    if w.rng.random() < 0.6:
        tasks = [w.host("measure") for _ in wants]
        for i, (_, act) in enumerate(exchanges):
            await act(s, HOST if i == 0 else 2 * HOST)
            s.not_yet(tasks[i], names[i])
        for task, want, name in zip(tasks, wants, names):
            await s.result(task, want, name)
    else:
        for (want, act), name in zip(exchanges, names):
            task = w.host("measure")
            await act(s, HOST)
            s.not_yet(task, name)
            await s.result(task, want, name)
            await w.delay(w.rng.uniform(0, 300 * US))
            s.quiet(f"after {name}")
    await s.finish()


def good(value):
    return value, lambda s, timeout: s.measurement(value, checksum(value), timeout)


def damaged(rng, value):
    sent, check = wrong_answer(rng, value)
    return "crc wrong", lambda s, timeout: s.measurement(sent, check, timeout)


def absent():
    return "no acknowledge", lambda s, timeout: s.no_answer(timeout)


def either_order(rng, failure, success):
    """Mostly the failure first: what comes after it shows whether it left something behind"""
    return [failure, success] if rng.random() < 0.75 else [success, failure]


async def one(w):
    await series(w, [good(some_value(w.rng))])


async def two(w):
    a = some_value(w.rng)
    await series(w, [good(a), good(some_value(w.rng, other_than=a))])


async def crc_wrong(w):
    await series(w, either_order(w.rng, damaged(w.rng, some_value(w.rng)), good(some_value(w.rng))))


async def no_acknowledge(w):
    await series(w, either_order(w.rng, absent(), good(some_value(w.rng))))


async def sensor_missing(w):
    await series(w, [absent() for _ in range(w.rng.randint(2, 4))])


SCENARIOS = {
    "one measurement": (one, 130_000),
    "two measurements": (two, 250_000),
    "crc wrong": (crc_wrong, 250_000),
    "no acknowledge": (no_acknowledge, 160_000),
    "sensor missing": (sensor_missing, 160_000),
}
