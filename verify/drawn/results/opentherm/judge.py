"""The partner for TASK.md: a boiler (OpenTherm slave) that listens on MOUT, answers on SOUT, and measures what the chip does."""

SIGNALS = {"MOUT": "out", "SOUT": "in"}
IDLE = {"SOUT": 0}

US, MS = 1e3, 1e6
HALF = 450 * US, 575 * US                       # half a bit, both directions
BIT = 900 * US, 1150 * US                       # from the middle of a bit to the middle of the next
SLACK = 50.0                                    # ns forgiven on every limit of the chip's edges
ANSWER = 20 * MS, 100 * MS                      # from the end of the request to the start of the answer
PAUSE = 100 * MS                                # from the end of the last frame to the next request
START = 10 * MS                                 # from the command to the request, if no pause is in the way
RESTART = 150 * MS                              # from the start of an answer to the next request, if the command has been there for START
RESULT = 50 * MS                                # from the start of an answer to the command's result
NO_ANSWER = 100 * MS, 130 * MS                  # from the end of the request to the result NO-ANSWER

READ_DATA, WRITE_DATA, READ_ACK, WRITE_ACK, DATA_INVALID, UNKNOWN_ID = 0, 1, 4, 5, 6, 7
TYPES = ["READ-DATA", "WRITE-DATA", "INVALID-DATA", "type 011", "READ-ACK", "WRITE-ACK", "DATA-INVALID", "UNKNOWN-DATAID"]


# ------------------------------------------------------------------------------------------------ frames

def frame(kind, ident, value, spare=0):
    """The 32 bits between start and stop bit, as a number, the parity bit on top"""
    f = kind << 28 | spare << 24 | ident << 16 | value
    return f | (bin(f).count("1") & 1) << 31


def words(f):
    return (f"{f:#010x} ({TYPES[f >> 28 & 7]}, ID {f >> 16 & 255}, value {f & 0xFFFF:#06x}, spare bits {f >> 24 & 15:04b}, "
            f"{'even' if bin(f).count('1') % 2 == 0 else 'ODD'} parity)")


def halves(bits):
    """Manchester: 1 is high-low, 0 is low-high"""
    return [x for b in bits for x in ((1, 0) if b else (0, 1))]


def bits_of(f):
    return [1] + [f >> i & 1 for i in range(31, -1, -1)] + [1]


# --------------------------------------------------------------------------------------------- the partner

class Boiler:
    def __init__(self, w):
        self.w = w
        self.request_end = None                 # the last fall of the last request on MOUT
        self.answer_start = None                # the first rise of the last answer on SOUT

    def tempo(self):
        """A function (level) -> ns for the halves of one answer, and the longest time that the answer may take"""
        r, lo, hi = self.w.rng, HALF[0] + 100, HALF[1] - 100
        style = r.choice(["fast", "slow", "even", "uneven", "restless"])
        if style == "restless":
            return lambda level: r.uniform(lo, hi)
        a = {"fast": lo, "slow": hi}.get(style) or r.uniform(lo, hi)
        b = r.choice([lo, hi, r.uniform(lo, hi)]) if style == "uneven" else a
        return lambda level: a if level else b

    async def listen(self, latest):
        """One request from MOUT. `latest`: the latest time for its first edge"""
        w = self.w
        moved = w.edges("MOUT", self.request_end + 1) if self.request_end is not None else []
        if moved or w.level("MOUT"):
            at = f"at {moved[0][0] / MS:.3f} ms" if moved else "now"
            w.fail(f"MOUT has to rest low outside a request, but it went high {at}")
        t = await w.rise("MOUT", latest - w.now)
        if t is None:
            w.fail(f"no request: MOUT should have risen by {latest / MS:.3f} ms")
        start, bits, at = t, [], t
        # the start bit: high, then low in its middle
        mid = await self.edge(at, *HALF, "the first half of the start bit")
        bits.append(1)
        while len(bits) < 34:
            n, level = len(bits), w.level("MOUT")
            name = "the stop bit" if n == 33 else f"bit {n} after the start bit"
            e = await w.edge("MOUT", "any", BIT[1] + SLACK)
            if e is None:
                w.fail(f"{name}: no edge in its middle; MOUT has stayed {'high' if level else 'low'} for more than {BIT[1] / US:.0f} us")
            gap = e - mid
            if gap < 737 * US:                  # an edge between two bits
                self.limits(gap, *HALF, f"from the middle of the bit before to the start of {name}")
                mid = await self.edge(e, *HALF, f"the first half of {name}")
            else:
                self.limits(gap, *BIT, f"from the middle of the bit before to the middle of {name}")
                mid = e
            bits.append(1 - w.level("MOUT"))    # low after the middle is a 1
        self.request_end = mid
        if not bits[33]:
            w.fail("the stop bit is 0, should be 1")
        f = 0
        for b in bits[1:33]:
            f = f << 1 | b
        return start, f

    async def edge(self, since, lo, hi, what):
        e = await self.w.edge("MOUT", "any", hi + SLACK)
        if e is None:
            self.w.fail(f"{what} lasts more than {hi / US:.0f} us")
        self.limits(e - since, lo, hi, what)
        return e

    def limits(self, ns, lo, hi, what):
        if not lo - SLACK <= ns <= hi + SLACK:
            self.w.fail(f"{what}: {ns / US:.2f} us, should be {lo / US:.0f} to {hi / US:.0f} us")

    async def send(self, levels, lengths):
        w = self.w
        t = self.answer_start = w.now
        for v, ns in zip(levels, lengths):
            w.drive("SOUT", v)
            t += ns
            await w.until(t)
        w.drive("SOUT", 0)

    async def exchange(self, command, args, request, answer, pause_ms=None, expect=None):
        """Give a command, take its request, answer, and look at the result.
        answer: the halves on SOUT, or None for silence; pause_ms: from the end of the request to the answer"""
        w = self.w
        told = w.now
        task = w.host(command, *args)
        box = {}

        async def watch():
            box["result"] = await task
            box["at"] = w.now
        w.start(watch())
        latest = told + START
        if self.answer_start is not None:
            latest = max(latest, self.answer_start + RESTART)
        start, got = await self.listen(latest)
        quiet = [t for t, v in w.edges("SOUT") if t <= start and t > 0 and not v]
        if self.answer_start is not None:
            gap = start - (quiet[-1] + 500 * US) if quiet and not w.level("SOUT") else 0
            if gap < PAUSE - US:
                w.fail(f"this request began {gap / MS:.3f} ms after the end of the last answer, should be {PAUSE / MS:.0f} ms or more")
        name = f"{command}({', '.join(map(hex, args))})"
        if got != request:
            w.fail(f"{name}: the request was {words(got)}, should be {words(request)}")
        end = self.request_end + 500 * US
        if answer:
            levels, lengths = answer
            await w.until(end + pause_ms * MS)
            if "at" in box:
                w.fail(f"{name}: result {box['result']!r} {(box['at'] - end) / MS:.3f} ms after the request, before any answer")
            w.start(self.send(levels, lengths))
            await w.delay(0)
            limit = w.now + RESULT
        else:
            self.answer_start = None
            limit = end + NO_ANSWER[1]
        while "at" not in box and w.now < limit:
            await w.delay(min(20 * US, limit - w.now + 1))
        if "at" not in box:
            w.fail(f"{name}: no result " + (f"{RESULT / MS:.0f} ms after the start of the answer" if answer else f"{NO_ANSWER[1] / MS:.0f} ms after the end of the request")
                   + f", should be {expect!r}")
        r = box["result"]
        if not answer and box["at"] < end + NO_ANSWER[0] - 0.1 * MS:
            w.fail(f"{name}: result {r!r} only {(box['at'] - end) / MS:.3f} ms after the end of the request; an answer may begin up to {ANSWER[1] / MS:.0f} ms after it")
        if not isinstance(r, (tuple, list)) or tuple(r) != expect:
            w.fail(f"{name}: result {show(r)}, should be {show(expect)}")

    async def finish(self):
        """Nothing more may come on MOUT"""
        w = self.w
        await w.delay(w.rng.uniform(1, 2) * MS)
        moved = w.edges("MOUT", self.request_end + 1)
        if moved or w.level("MOUT"):
            w.fail(f"MOUT moved at {moved[0][0] / MS:.3f} ms, after the request was over" if moved else "MOUT has to rest low")
        w.note("end of the run")


def show(r):
    if isinstance(r, (tuple, list)) and len(r) == 2 and type(r[1]) is int:
        return f"({r[0]!r}, {r[1]:#06x})"
    return repr(r)


# --------------------------------------------------------------------------------------------- contents

def draw(w, command=None):
    """A command with random contents: (command, args, request, type of the good answer, ID, value of the good answer)"""
    r = w.rng
    command = command or r.choice(["status", "boiler_temperature", "control_setpoint"])
    if command == "status":
        flags = r.randrange(32)
        return command, (flags,), frame(READ_DATA, 0, flags << 8), READ_ACK, 0, flags << 8 | r.randrange(128)
    if command == "boiler_temperature":
        value = r.choice([r.randrange(-40 * 256, 0), r.randrange(127 * 256 + 1)])
        return command, (), frame(READ_DATA, 25, 0), READ_ACK, 25, value & 0xFFFF
    value = r.randrange(100 * 256 + 1)
    taken = value if r.random() < 0.25 else r.randrange(value + 1)           # the boiler may take less than it is asked for
    return command, (value,), frame(WRITE_DATA, 1, value), WRITE_ACK, 1, taken


def good(w, d):
    """The good answer: (32 bits, result)"""
    spare = w.rng.choice([0, 0, w.rng.randrange(1, 16)])
    return frame(d[3], d[4], d[5], spare), ("ACK", d[5])


def refused(w, d):
    kind = w.rng.choice([DATA_INVALID, UNKNOWN_ID])
    return frame(kind, d[4], w.rng.choice([0, d[5], w.rng.randrange(1 << 16)])), (TYPES[kind], None)


def wrong_contents(w, d, fault):
    """Parity, type or ID is wrong, and nothing else"""
    r, (_, _, _, kind, ident, value) = w.rng, d
    if fault in ("parity", "parity of a refusal"):
        kind = kind if fault == "parity" else r.choice([DATA_INVALID, UNKNOWN_ID])
        return frame(kind, ident, value) ^ 1 << r.choice([31, r.randrange(24, 28), r.randrange(16), r.randrange(16)])
    if fault == "type":
        return frame(READ_ACK + WRITE_ACK - kind, ident, value)
    if fault == "type of a request":            # often the type of this very request
        return frame(r.choice([kind - READ_ACK, r.randrange(4)]), ident, value)
    ident = r.choice([ident ^ 1 << r.randrange(8), r.choice([x for x in (0, 1, 25) if x != ident])])
    return frame(kind if fault == "ID" else r.choice([DATA_INVALID, UNKNOWN_ID]), ident, value)


def wrong_signal(w, f, fault):
    """The halves of an answer with one fault in the line code"""
    r, h = w.rng, halves(bits_of(f))
    if fault == "no edge":                      # a bit without an edge in its middle
        n = r.randrange(1, 33)
        h[2 * n] = h[2 * n + 1] = r.randrange(2)
    elif fault == "cut":                        # the boiler falls silent
        h = h[:2 * r.choice([33, r.randrange(2, 34)])]
    else:                                       # the stop bit is 0
        h[66:] = [0, 1]
    return h


def timed(tempo, h):
    return h, [tempo(v) for v in h]


def near(w, lo, hi):
    """Often at one of the limits"""
    return w.rng.choice([lo + 0.01, hi - 0.05, w.rng.uniform(lo + 0.01, hi - 0.05), w.rng.uniform(lo + 0.01, hi - 0.05)])


def split(w, answers):
    """Two pauses before two answers, such that the run stays under 300 ms with a chip of nominal speed, if the second command comes at once"""
    spare = 120 - sum(sum(lengths) for _, lengths in answers) / MS - 2 * 20
    a = near(w, 0, spare)
    return 20 + a, 20 + w.rng.uniform(0.01, max(0.02, spare - a))


# --------------------------------------------------------------------------------------------- scenarios

async def begin(w):
    await w.delay(w.rng.uniform(0, 2) * MS)
    w.check(w.level("MOUT") == 0 and len(w.edges("MOUT")) <= 1, "MOUT has to rest low from the start")
    return Boiler(w)


async def single(w, d, make):
    b = await begin(w)
    f, result = make(w, d)
    await b.exchange(*d[:3], timed(b.tempo(), halves(bits_of(f))), near(w, 20, 99.9), result)
    await b.finish()


async def answered(w):
    await single(w, draw(w), good)


async def refusal(w):
    await single(w, draw(w, w.rng.choice(["boiler_temperature", "control_setpoint"])), refused)


async def double(w, makes, late=0.4):
    """Two exchanges, the second command as soon as the first has its result, or (so often: late) only when the pause is over. makes: (w, d) -> (halves, result)"""
    b = await begin(w)
    s, t, c = "status", "boiler_temperature", "control_setpoint"
    commands = w.rng.choice([(s, s), (t, t), (c, c), (c, t), (c, t), (t, c), (s, t), (c, s)])
    todo = []
    for make, command in zip(makes, commands):
        d = draw(w, command)
        h, result = make(w, d)
        todo.append((d, timed(b.tempo(), h), result))
    for (d, answer, result), pause in zip(todo, split(w, [t[1] for t in todo])):
        if b.answer_start is not None and w.rng.random() < late:
            await w.until(b.answer_start + RESTART + w.rng.uniform(-9, 20) * MS)        # from here on the request has to begin within START of the command
        await b.exchange(*d[:3], answer, pause, result)
    await b.finish()


def fine(w, d):
    f, result = good(w, d)
    return halves(bits_of(f)), result


def fine_or_refused(w, d):
    if d[0] == "status" or w.rng.random() < 0.5:
        return fine(w, d)
    f, result = refused(w, d)
    return halves(bits_of(f)), result


async def two_in_a_row(w):
    await double(w, [fine_or_refused, fine])


async def broken(w, faults, make, then_good, late=0.4):
    """A broken answer, then a good one (so often) or one that is broken, mostly in another way"""
    first, second = w.rng.sample(faults, 2)
    makes = [lambda w, d: (make(w, d, first), ("BAD-ANSWER", None))]
    makes.append(fine if w.rng.random() < then_good else lambda w, d: (make(w, d, second), ("BAD-ANSWER", None)))
    await double(w, makes, late)


async def broken_signal(w):
    # never late: a pause that is counted from the fault instead of the end of the answer shows only without delay
    await broken(w, ["no edge", "no edge", "cut", "stop"], lambda w, d, fault: wrong_signal(w, frame(*d[3:]), fault), 0.5, late=0)


async def broken_contents(w):
    await broken(w, ["parity", "parity of a refusal", "type", "type of a request", "ID", "ID of a refusal"], lambda w, d, fault: halves(bits_of(wrong_contents(w, d, fault))), 0.1)


async def no_answer(w):
    b = await begin(w)
    await b.exchange(*draw(w)[:3], None, expect=("NO-ANSWER", None))
    d = draw(w)
    h, result = fine(w, d)
    answer = timed(b.tempo(), h)
    await b.exchange(*d[:3], answer, near(w, 20, 117 - sum(answer[1]) / MS), result)
    await b.finish()


SCENARIOS = {
    "answered": (answered, 250_000),
    "refused": (refusal, 250_000),
    "two in a row": (two_in_a_row, 450_000),
    "broken signal": (broken_signal, 400_000),
    "broken contents": (broken_contents, 450_000),
    "no answer": (no_answer, 400_000),
}
