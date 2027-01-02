"""Test of a SENT receiver (TASK.md). The partner is the sensor: it sends good and damaged messages, and the host's get_message must
give exactly the good ones."""

SIGNALS = {"SENT": "in"}
IDLE = {"SENT": 1}

US = 1e3
CAL_MIN, CAL_MAX = 134.5 * US, 201.5 * US       # 56 ticks of 2.4 to 3.6 us, a little inside
NOT_CAL_LOW, NOT_CAL_HIGH = 122.4 * US, 210.1 * US
SAME, OTHER = 0.0139, 0.0173                    # differences that must pass, and that must not (the task: 1.40 % and 1.72 %)
JITTER = 0.098 * US
READY = 1000 * US                               # a message must be ready so long after its last edge
COMMAND = 2000 * US
TABLE = [0, 13, 7, 10, 14, 3, 9, 4, 1, 12, 6, 11, 15, 2, 8, 5]
PARTS = ["status"] + [f"data {i}" for i in range(1, 7)] + ["CRC"]


def crc(nibbles, extra=True):
    c = 5
    for n in list(nibbles) + ([0] if extra else []):
        c = TABLE[c] ^ n
    return c


def nibbles(a, b):
    return [a >> 8, a >> 4 & 15, a & 15, b & 15, b >> 4 & 15, b >> 8]


def contents(n):
    """(status, value 1, value 2) of eight nibbles"""
    return n[0], n[1] << 8 | n[2] << 4 | n[3], n[6] << 8 | n[5] << 4 | n[4]


def show(m):
    try:
        return f"(status {m[0]:#x}, {m[1]:#05x}, {m[2]:#05x})"
    except Exception:
        return repr(m)


def by_the_rules(pulses):
    """{number of the last pulse: contents}: the good messages in a list of pulse lengths, from the rules of the task alone. Also makes
    sure that the partner sends nothing that the task leaves open."""
    good, before, cal, got, ok = {}, None, None, [], False
    for i, ns in enumerate(pulses):
        if 134.4 * US <= ns <= 201.6 * US:
            d = abs(ns - before) / before if before else 0
            assert d <= 0.0140 or d >= 0.0172, f"calibration differs by {d}"
            before, cal, got, ok = ns, ns, [], d < 1 / 64
            continue
        assert ns < 122.5 * US or ns > 210 * US, f"pulse of {ns} ns"
        if cal is None:
            continue
        ticks = ns / (cal / 56)
        assert abs(ticks - round(ticks)) < 0.1 or ns > 210 * US, f"{ticks} ticks"
        got.append(round(ticks) - 12)
        if not 0 <= got[-1] <= 15:
            cal = None
        elif len(got) == 8:
            if ok and crc(got[1:7]) == got[7]:
                good[i] = contents(got)
            cal = None
    return good


class Plan:
    """What the sender is going to do: a list of pulses, and the messages in it"""

    def __init__(self, rng, cal=None):
        self.rng, self.pulses, self.good, self.dropped = rng, [], {}, []
        self.cal = cal or self.any_cal()            # the latest calibration pulse, ns
        self.tick = self.cal / 56                   # the sender's tick now, ns
        self.lows = []                              # the low part of each pulse, ns
        self.first = True
        self.last = None
        self.holds = set()                          # numbers of the pulses that last until the host has fetched everything

    def any_cal(self):
        r = self.rng
        return r.choice([r.uniform(CAL_MIN, CAL_MAX), r.uniform(CAL_MIN, CAL_MIN * 1.01), r.uniform(CAL_MAX * 0.99, CAL_MAX)])

    def near(self, most=SAME, least=0.0, sign=None):
        """A calibration pulse that differs from the one before by a share between these"""
        r = self.rng
        sign = sign or r.choice([-1, 1])
        for s in (sign, -sign):
            new = self.cal * (1 + s * r.uniform(least, most))
            if CAL_MIN <= new <= CAL_MAX:
                return new
        raise AssertionError("no room for the calibration pulse")

    def drift(self):
        r = self.rng
        return self.near(*r.choice([(0.0005, 0), (0.005, 0), (SAME, 0), (SAME, 0.012)]))

    def text(self):
        """Random contents: status, value 1, value 2"""
        r = self.rng

        def value():
            return r.choice([r.randrange(4096)] * 6 + [0, 0xFFF, r.randrange(16) * 0x111, 1 << r.randrange(12)])
        return r.randrange(16), value(), value()

    def pulse(self, ns):
        self.pulses.append(ns)
        self.lows.append(self.low())

    def low(self):
        return self.rng.uniform(4.02, 5.98) * self.tick

    def ticks(self, n):
        self.pulse(n * self.tick + self.rng.uniform(-JITTER, JITTER))

    def message(self, text=None, cal=None, lead=None, sent=None, why=None, cut=None, pause=None, no_cal=None, extra=None):
        """One message. text: its contents; cal: length of its calibration pulse; sent: the 8 nibble pulses in ticks, if they are not those
        of the contents; why: it has to be dropped, and why; cut: only so many nibble pulses; pause: (number, ns) a pause in the place
        of this nibble pulse; no_cal: a pulse of this length in the place of the calibration pulse; extra: (number, ns) a pulse too many, before
        this nibble pulse"""
        r = self.rng
        text = text or self.text()
        cal = cal or (self.cal if self.first else self.drift())
        d = nibbles(*text[1:])
        sent = sent or [12 + n for n in [text[0]] + d + [crc(d)]]
        lo, hi = max(134.4 * US, cal - JITTER), min(201.6 * US, cal + JITTER)
        self.tick = r.uniform(lo, hi) / 56                # the calibration pulse has its own 0.1 us
        if no_cal:
            self.pulse(no_cal)
        else:
            self.pulse(cal)
            self.cal, self.first = cal, False
        for i, n in enumerate(sent[:cut]):
            if extra and extra[0] == i:
                self.pulse(extra[1])
            if pause and pause[0] == i:
                self.pulse(pause[1])
            else:
                self.ticks(n)
        if why:
            self.dropped.append((text, why))
        else:
            self.good[len(self.pulses) - 1] = text
        self.last = text

    def hold(self):
        """The sender pauses until the host has fetched everything"""
        self.holds.add(len(self.pulses))
        self.pulse(NOT_CAL_HIGH)                    # at least; the sender makes it longer

    def finish(self):
        rules = by_the_rules(self.pulses)
        assert rules == self.good, f"the plan {self.good} is not what the rules give: {rules}"


class Sender:
    """Puts a plan on the wire"""

    def __init__(self, w, plan):
        plan.finish()
        self.w, self.plan = w, plan
        self.due = []                               # [(time of the last edge, contents)] of the good messages so far
        self.done = False
        self.fetched = 0                            # how many of them the host has

    async def run(self):
        w, p = self.w, self.plan
        t = w.now
        for i, ns in enumerate(p.pulses + [None]):  # the last edge ends the last pulse; then the wire stays high
            await w.until(t)
            w.drive("SENT", 0)
            if i - 1 in p.good:
                self.due.append((t, p.good[i - 1]))
                w.note(f"message complete: {show(p.good[i - 1])}")
            await w.until(t + (p.low() if ns is None else p.lows[i]))
            w.drive("SENT", 1)
            if i in p.holds:
                while self.fetched < len(self.due):
                    await w.delay(20 * US)
                t = max(t, w.now)
            if ns is not None:
                t += ns
        self.done = True


class Reader:
    """The host's side: fetches, and compares"""

    def __init__(self, w, sender):
        self.w, self.s, self.n = w, sender, 0

    async def fetch(self):
        """One get_message. True if it gave a message"""
        w, s = self.w, self.s
        asked = w.now
        r = await w.host("get_message")
        if w.now - asked > COMMAND:
            w.fail(f"get_message took {(w.now - asked) / US:.0f} us, allowed are {COMMAND / US:.0f} us")
        if r is None:
            if self.n < len(s.due) and s.due[self.n][0] + READY < asked:
                t, m = s.due[self.n]
                w.fail(f"get_message gave None, but message {self.n + 1}, {show(m)}, was complete {(asked - t) / US:.0f} us before the command")
            return False
        try:
            r = tuple(r)
            right = len(r) == 3 and all(isinstance(x, int) for x in r)
        except TypeError:
            right = False
        if not right:
            w.fail(f"get_message gave {r!r}; it should give None or (status, value1, value2)")
        want = s.due[self.n][1] if self.n < len(s.due) else None
        if r != want:
            hint = ""
            if want and r in [m for _, m in s.due[self.n + 1:]]:
                hint = "; that is a later message, so one is missing"
            elif r in [m for m, _ in s.plan.dropped]:
                hint = "; that one had to be dropped: " + next(y for m, y in s.plan.dropped if m == r)
            elif r in [m for _, m in s.due[:self.n]]:
                hint = "; that one was fetched before"
            should = f"expected good message number {self.n + 1}, {show(want)}" if want else f"expected None: all {self.n} good messages so far were fetched"
            w.fail(f"get_message gave {show(r)}, {should}{hint}")
        self.n += 1
        s.fetched = self.n
        return True

    async def rest(self):
        """After the last edge: everything that is still waiting, and then nothing more"""
        w, s = self.w, self.s
        if s.due:
            await w.until(s.due[-1][0] + READY + 1 * US)
        while self.n < len(s.due):
            await self.fetch()
        await w.delay(w.rng.uniform(0, 300 * US))
        await self.fetch()

    async def live(self, sending):
        """Fetch now and then while messages arrive"""
        w = self.w
        pace = w.rng.choice([100, 600, 1500]) * US
        while not sending.done:
            await w.delay(w.rng.uniform(1 * US, pace))
            await self.fetch()


async def play(w, plan, live):
    sender = Sender(w, plan)
    reader = Reader(w, sender)
    if w.rng.random() < 0.3:
        await reader.fetch()                        # nothing there yet
    await w.delay(w.rng.choice([w.rng.uniform(1, 100), w.rng.uniform(100, 190), w.rng.uniform(190, 1500)]) * US)
    sending = w.start(sender.run())
    if live:
        await reader.live(sending)
    await sending
    await reader.rest()


# ------------------------------------------------------------------------------------------------------------------- the scenarios

async def back_to_back(w):
    """Sixteen good messages without a gap, a clock that drifts, all of them fetched afterwards"""
    r = w.rng
    count, way = 16, r.choice(["steady", "up", "down", "wander"])
    start = {"up": r.uniform(CAL_MIN, CAL_MIN * 1.03), "down": r.uniform(CAL_MAX * 0.97, CAL_MAX)}.get(way)
    p = Plan(r, start)
    twice = r.randrange(1, count)
    for i in range(count):
        cal = None
        if i and way == "steady":
            cal = p.near(0.0005)
        elif i and way in ("up", "down"):
            cal = p.near(SAME, 0.011, 1 if way == "up" else -1)
        p.message(p.last if i == twice else None, cal)
    await play(w, p, live=False)


async def long_run(w):
    """More messages than can wait at the same time, in two or three parts; the sender's clock goes through its whole range"""
    r = w.rng
    up = r.random() < 0.5
    p = Plan(r, r.uniform(CAL_MIN, CAL_MIN * 1.005) if up else r.uniform(CAL_MAX * 0.995, CAL_MAX))
    count = 34
    stops = r.choice([{16, 32}, {r.randrange(10, 17), r.randrange(20, 27)}])
    for i in range(count):
        if i in stops:
            p.hold()
        room = CAL_MAX / p.cal if up else p.cal / CAL_MIN
        p.message(cal=p.near(SAME, 0.0125, 1 if up else -1) if i and room > 1.0145 else None)
    await play(w, p, live=True)


async def joining(w):
    """The chip begins to listen in the middle of a message; the host fetches while messages arrive"""
    r = w.rng
    p = Plan(r)
    text = p.text()
    d = nibbles(*text[1:])
    k = r.choice([8, 8, r.randrange(1, 8)])
    for n in ([text[0]] + d + [crc(d)])[-k:]:
        p.ticks(12 + n)
    p.dropped.append((text, "the chip has not seen its calibration pulse"))
    for i in range(r.randrange(9, 14)):
        p.message(p.last if i and r.random() < 0.2 else None)
    await play(w, p, live=True)


def bad_crc(p, kind):
    r = p.rng
    while True:
        text = p.text()
        d = nibbles(*text[1:])
        right, n = crc(d), [text[0]] + d
        if kind == "one bit":                       # one bit of the data or of the CRC turned over on the way
            n += [right]
            n[r.randrange(1, 8)] ^= 1 << r.randrange(4)
        else:                                       # the form of the editions before 2010, without the zero nibble
            n += [crc(d, extra=False)]
        if crc(n[1:7]) != n[7]:
            p.message(contents(n), sent=[12 + x for x in n], why=f"its CRC nibble is {n[7]:#x} and should be {crc(n[1:7]):#x}")
            return


def extra_pulse(p, long):
    """All eight nibbles are right, but a pulse out of range stands between them"""
    r = p.rng
    cal = p.cal if p.first else p.drift()
    ticks, at = r.choice([28, 30, 33]) if long else r.randrange(8, 12), r.randrange(8)
    p.message(cal=cal, extra=(at, ticks * cal / 56), why=f"there is a pulse of {ticks} ticks before its {PARTS[at]} pulse")


def bad_nibble(p, long, kept=True, status=False):
    """One pulse out of range. The CRC fits to what a careless receiver would take the pulse for: the lower four bits (kept), or the
    nearest nibble"""
    r = p.rng
    cal = p.cal if p.first else p.drift()
    most = min(50, int((NOT_CAL_LOW - JITTER) / ((cal + JITTER) / 56)))
    ticks = r.choice([28, 28, r.randrange(28, most + 1)] if long else [11, 11, r.randrange(8, 12)])
    taken = ticks - 12 & 15 if kept else 15 if long else 0
    at = 0 if status else r.randrange(1, 8)
    while True:
        text = p.text()
        n = [text[0]] + nibbles(*text[1:])
        if at < 7:
            n[at] = taken
        n.append(crc(n[1:7]))
        if n[7] == taken or at < 7:
            break
    sent = [12 + x for x in n]
    sent[at] = ticks
    p.message(contents(n), cal, sent=sent, why=f"its {PARTS[at]} pulse has {ticks} ticks")


async def damaged(w):
    """Wrong CRCs, pulses out of range and messages broken off, with good ones between"""
    r = w.rng
    p = Plan(r)
    kinds = ["one bit", "old CRC", "cut", "status", "extra"] + [(long, kept) for long in (False, True) for kept in (False, True)]
    r.shuffle(kinds)
    for _ in range(r.randrange(2)):
        p.message()
    for kind in kinds:
        if kind in ("one bit", "old CRC"):
            bad_crc(p, kind)
        elif kind == "cut":
            k = r.choice([7, r.randrange(8)])
            p.message(cut=k, why=f"it was broken off after {k} nibbles")
        elif kind == "extra":
            extra_pulse(p, r.random() < 0.5)
        elif kind == "status":
            bad_nibble(p, r.random() < 0.5, status=True)
        else:
            bad_nibble(p, *kind)
        for _ in range(min(r.choice([1, 2] if kind == "cut" else [0, 1, 1, 2]), 15 - len(p.good))):      # no more than 16 may be waiting
            p.message()
    p.message()
    await play(w, p, live=r.random() < 0.5)


async def clock(w):
    """Calibration pulses that differ from the one before by a little less and a little more than 1/64"""
    r = w.rng
    p = Plan(r, r.uniform(CAL_MIN * 1.15, CAL_MAX / 1.15))

    def jump(new):
        d = (new - p.cal) / p.cal * 100
        p.message(cal=new, why=f"its calibration pulse differs by {d:+.2f} % from the one before")

    def edge_steps():                               # just too much, once in each direction
        for s in r.sample([-1, 1], 2):
            jump(p.near(0.0177, OTHER, s))
            for _ in range(r.randrange(1, 3)):
                p.message(cal=p.near(SAME, 0.0125))

    def allowed():                                  # just little enough, in each direction
        for s in r.sample([-1, 1], 2):
            p.message(cal=p.near(SAME, 0.0133, s))

    def outlier():                                  # one pulse is off, the next one as before: two are lost
        back = p.cal
        jump(p.near(0.07, 0.03))
        jump(back * (1 + r.uniform(-0.005, 0.005)))
        p.message(cal=p.near(0.005))

    p.message()
    p.message(cal=p.near(0.005))
    parts = [edge_steps, allowed, outlier]
    r.shuffle(parts)
    for f in parts:
        f()
    await play(w, p, live=r.random() < 0.5)


async def pauses(w):
    """Pulses that are neither nibble nor calibration pulse: the sender pauses between messages, within one, or a calibration pulse is spoilt"""
    r = w.rng
    p = Plan(r)

    def long(extra):
        """A long time. Sometimes one that looks like `extra` to a counter that has gone round"""
        if r.random() < 0.8:
            return 65536 / r.choice([60, 30]) * US + extra
        return r.choice([r.uniform(NOT_CAL_HIGH, 260 * US), r.uniform(250, 4000) * US])

    def between():
        p.pulse(long(p.cal))
        if r.random() < 0.5:                        # the calibration pulse after the pause is compared with the one before it
            cal = p.near(0.05, 0.02)
            p.message(cal=cal, why=f"its calibration pulse differs by {(cal - p.cal) / p.cal * 100:+.2f} % from the one before the pause")
        p.message()

    def spoilt(ns):
        why = f"a pulse of {ns / US:.1f} us stands in the place of its calibration pulse"
        p.message(cal=p.cal, no_cal=ns, why=why)

    def within():
        text, at = p.text(), r.randrange(8)
        d = nibbles(*text[1:])
        n = ([text[0]] + d + [crc(d)])[at]
        cal = p.drift()
        ns = long((12 + n) * cal / 56)
        if r.random() < 0.5:                        # the sender goes on afterwards where it stopped
            p.message(text, cal, extra=(at, ns), why=f"there is a pause of {ns / US:.0f} us before its {PARTS[at]} pulse")
            return
        cut = r.choice([None, at + 1])
        p.message(text, cal, pause=(at, ns), cut=cut, why=f"there is a pause of {ns / US:.0f} us in the place of its {PARTS[at]} pulse")

    parts = [between, lambda: spoilt(r.choice([long(p.cal), r.uniform(NOT_CAL_HIGH, 212 * US)])),
             lambda: spoilt(r.choice([r.uniform(100 * US, NOT_CAL_LOW), r.uniform(121 * US, NOT_CAL_LOW)])), within]
    r.shuffle(parts)
    p.message()
    for f in parts:
        f()
        for _ in range(r.randrange(1, 3)):
            p.message()
    await play(w, p, live=r.random() < 0.5)


SCENARIOS = {
    "back to back": (back_to_back, 60_000),
    "long run": (long_run, 120_000),
    "joining in": (joining, 60_000),
    "damaged messages": (damaged, 60_000),
    "clock steps": (clock, 60_000),
    "pauses": (pauses, 80_000),
}
