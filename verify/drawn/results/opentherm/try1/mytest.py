"""My judge of the OpenTherm master: the boiler, with the limits of TASK.md. Times in ns."""
import os

SIGNALS = {"MOUT": "out", "SOUT": "in"}
IDLE = {"SOUT": 0}
SPEEDUP = int(os.environ.get("SPEEDUP", 1))             # all times divided by this, for fast.py
US, MS = 1e3 / SPEEDUP, 1e6 / SPEEDUP
LO, HI = 450 * US, 575 * US
TOL = 20                                    # ns: the chip moves wires in steps of 8.33 ns
GOOD = {0: 4, 1: 5}


def frame(kind, ident, value, spare=0):
    n = kind << 28 | spare << 24 | ident << 16 | value
    return n | (bin(n).count("1") & 1) << 31


def halves(word, stop=(1, 0)):
    """68 levels"""
    out = [1, 0]
    for i in range(31, -1, -1):
        out += [1, 0] if word >> i & 1 else [0, 1]
    return out + list(stop)


def timing(w):
    """a function that gives the length of each half"""
    r = w.rng
    kind = r.choice(["min", "max", "nominal", "random", "random", "extremes", "highlong", "lowlong", "first", "drift"])
    w.note("halves " + kind)
    n = [0]
    def length(level):
        n[0] += 1
        return {"min": LO, "max": HI, "nominal": 500 * US, "random": r.uniform(LO, HI), "extremes": r.choice([LO, HI]),
                "highlong": HI if level else LO, "lowlong": LO if level else HI, "first": HI if n[0] & 1 else LO,
                "drift": LO + (HI - LO) * min(1, n[0] / 68)}[kind]
    return length


class Boiler:
    def __init__(self, w):
        self.w, self.start, self.sending, self.after_answer, self.rises = w, None, None, False, 0

    async def send(self, levels):
        w, length = self.w, timing(self.w)
        for v in levels:
            w.drive("SOUT", v)
            await w.delay(length(v))
        w.drive("SOUT", 0)

    async def request(self, want, given):
        """Measure a request from its first rise to its end; gives the time of the end"""
        w = self.w
        t = await w.wait_level("MOUT", 1, 300 * MS)
        if t is None:
            w.fail("no request")
        falls = [x for x, v in w.edges("SOUT") if not v and x > 0]
        if self.sending is not None and not self.sending.done:
            w.fail("request during the answer")
        latest = given + 10 * MS
        if self.after_answer:
            w.check(t >= falls[-1] + 100.5 * MS - TOL, f"request {(t - falls[-1]) / MS:.3f} ms after the last fall of the answer")
            latest = max(latest, self.start + 150 * MS)
        w.check(t <= latest, f"request {(t - latest) / MS:.3f} ms too late")
        w.check(t >= given, "request before the command")
        # the levels of the halves, rebuilt from the edges alone
        got, level, last = [1], 1, t
        while len(got) < 68:
            e = await w.edge("MOUT", "any", 1160 * US)
            if e is None:
                break
            d, level = e - last, 1 - level
            if LO - TOL <= d <= HI + TOL:
                got.append(level)
            elif 2 * LO - TOL <= d <= 2 * HI + TOL:
                got += [1 - level, level]
            else:
                w.fail(f"{d / US:.3f} us between two edges of the request")
            last = e
        w.check(got == halves(want), f"request {''.join(map(str, got))}, should be {''.join(map(str, halves(want)))}")
        w.check(level == 0, "MOUT high after the request")
        return last + 500 * US

    async def exchange(self, command, args, answer, delay=None):
        """answer(kind, ident, value) gives (levels or None, result)"""
        w, r = self.w, self.w.rng
        kind, ident, value = {"status": (0, 0, (args or (0,))[0] << 8), "control_setpoint": (1, 1, (args or (0,))[0]),
                              "boiler_temperature": (0, 25, 0)}[command]
        levels, result = answer(kind, ident, value)
        w.note(f"{command}{args} -> {result}")
        given = w.now
        host = w.host(command, *args)
        end = await self.request(frame(kind, ident, value), given)
        w.check(not host.done, "a result before the answer")
        edges = len(w.edges("MOUT"))
        if levels is None:
            self.after_answer = False
            got = await host
            w.check(100 * MS <= w.now - end <= 130 * MS, f"NO-ANSWER {(w.now - end) / MS:.3f} ms after the request")
        else:
            await w.until(end + (delay if delay is not None else r.choice([20 * MS, 100 * MS, r.uniform(20, 100) * MS])))
            w.check(not host.done, "a result before the answer")
            self.start, self.after_answer = w.now, True
            self.sending = w.start(self.send(levels))
            got = await host
            w.check(w.now - self.start <= 50 * MS, f"result {(w.now - self.start) / MS:.3f} ms after the start of the answer")
        w.check(isinstance(got, (tuple, list)) and tuple(got) == result, f"result {got}, should be {result}")
        w.check(len(w.edges("MOUT")) == edges and w.level("MOUT") == 0, "MOUT moved outside a request")

    async def quiet(self, ns):
        w = self.w
        n = len(w.edges("MOUT"))
        await w.delay(ns)
        w.check(len(w.edges("MOUT")) == n and w.level("MOUT") == 0, "MOUT moved without a command")


def command(w):
    r = w.rng
    c = r.choice(["status", "control_setpoint", "boiler_temperature"])
    return c, {"status": (r.choice([0, 31, r.randrange(32)]),), "control_setpoint": (r.choice([0, 25600, 0x5555, 0x3A40, r.randrange(25601)]),),
               "boiler_temperature": ()}[c]


def good(w):
    r = w.rng
    def f(kind, ident, value):
        v = r.choice([0, 0xFFFF, 0xAAAA, 0x5555, 0xFB40, r.randrange(65536), r.randrange(65536)])
        if ident == 0:
            v = value | r.randrange(256)
        return halves(frame(GOOD[kind], ident, v, r.choice([0, 15, r.randrange(16)]))), ("ACK", v)
    return f


def refuse(w):
    r = w.rng
    def f(kind, ident, value):
        if ident == 0:
            return good(w)(kind, ident, value)
        t = r.choice([6, 7])
        return halves(frame(t, ident, r.randrange(65536), r.randrange(16))), ({6: "DATA-INVALID", 7: "UNKNOWN-DATAID"}[t], None)
    return f


def nothing(w):
    return lambda *a: (None, ("NO-ANSWER", None))


FAULTS = ["parity", "type", "id", "code", "code", "codes", "cut", "cut", "stop"]


def broken(w, what=None):
    r = w.rng
    def f(kind, ident, value):
        fault = what or r.choice(FAULTS)
        w.note("fault " + fault)
        t, i, v, s = GOOD[kind], ident, r.randrange(65536), r.randrange(16)
        if fault == "type":
            t = r.choice([x for x in range(6) if x != t])
        if fault == "id":
            i, t = r.choice([x for x in (0, 1, 25, ident ^ 1 << r.randrange(8), r.randrange(256)) if x != ident]), r.choice([t, t, 6, 7])
        n = frame(t, i, v, s)
        if fault == "parity":
            n ^= 1 << r.randrange(32)
        h = halves(n)
        if fault == "code":
            k = r.choice([1, 32, 33, r.randrange(1, 34)])
            h[2 * k] = h[2 * k + 1] = r.randrange(2)
        if fault == "codes":
            for k in r.sample(range(1, 34), r.randrange(2, 12)):
                h[2 * k] = h[2 * k + 1] = r.randrange(2)
        if fault == "cut":
            h = h[:r.choice([1, 2, 3, 64, 65, 66, r.randrange(1, 67)])]
        if fault == "stop":
            h[66:] = r.choice([[0, 1], [0, 0], [1, 1]])
        return h, ("BAD-ANSWER", None)
    return f


async def several(w, kinds, n, gap):
    b = Boiler(w)
    for _ in range(n):
        c, a = command(w)
        await b.exchange(c, a, w.rng.choice(kinds)(w))
        if gap(w):
            await b.quiet(gap(w) * w.rng.random())
    await b.quiet(60 * MS)


async def good_ones(w):
    await several(w, [good], 4, lambda w: 0)


async def refused(w):
    await several(w, [refuse, good], 3, lambda w: 0)


async def faults(w):
    await several(w, [broken, broken, good], 4, lambda w: 0)


async def silence(w):
    await several(w, [nothing, good, broken], 4, lambda w: 0)


async def mixed_gaps(w):
    await w.delay(w.rng.uniform(0, 30) * MS)
    await several(w, [good, refuse, broken, nothing], 5, lambda w: w.rng.choice([0, 2 * MS, 150 * MS, 400 * MS]))


async def page_examples(w):
    b = Boiler(w)
    await b.exchange("control_setpoint", (0x3A40,), lambda *a: (halves(0x50013A40), ("ACK", 0x3A40)), 20 * MS)
    await b.exchange("boiler_temperature", (), lambda *a: (halves(0xC0193580), ("ACK", 0x3580)), 100 * MS)
    for fault in ("type", "id"):
        await b.exchange("boiler_temperature", (), broken(w, fault))
    await b.exchange("status", (3,), good(w))


SCENARIOS = {"good": (good_ones, 2_500_000), "refused": (refused, 2_000_000), "faults": (faults, 2_500_000), "silence": (silence, 2_500_000),
             "mixed with gaps": (mixed_gaps, 6_000_000), "examples of the page": (page_examples, 3_000_000)}
