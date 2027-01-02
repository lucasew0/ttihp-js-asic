"""My judge for TASK.md: a strict computer on the link."""
SIGNALS = {"TIP": "od", "RING": "od"}
US, MS = 1e3, 1e6
OTHER = {"TIP": "RING", "RING": "TIP"}
EPS = 20.0                                          # ns, the bench's own steps


class Computer:
    def __init__(self, w, style):
        self.w, self.r, self.style = w, w.rng, style
        self.high = w.now                           # since when both wires are high
        self.pulls = 0                              # how often the chip has had to pull a wire
        self.seen = {}                              # how long the chip took, in us
        self.free_pull = 0                          # and how often it may have or not: both wires fell at once
        self.slow_left = w.rng.randrange(1, 3) if style == "slow moments" else 0
        self.slow_p = 0.01

    # ---- my own times
    def _pick(self, lo, hi):
        s = self.style
        if s == "fastest":
            return lo
        if s == "slowest":
            return hi
        if s in ("fast", "slow moments"):
            return self.r.uniform(lo, min(hi, lo + 3 * US))
        if s == "extremes":                         # (the longest pauses seldom: the simulation takes its time)
            return hi if self.r.random() < (0.5 if hi <= 200 * US else 0.04) else lo
        return lo * (hi / lo) ** self.r.random()

    def _slow(self):
        if self.slow_left and self.r.random() < self.slow_p:
            self.slow_left -= 1
            return self.r.choice((84.9 * MS, self.r.uniform(1 * MS, 84.9 * MS)))
        return 0

    def step(self):
        return self._slow() or self._pick(1 * US, 200 * US)

    def gap(self):
        return self._slow() or self._pick(2 * US, 1 * MS if self.style != "mixed" else 100 * US)

    def pause(self):
        return self._pick(20 * US, 20 * MS if self.style != "mixed" else 3 * MS)

    # ---- bits
    async def expect(self, name, level, limit, what, since):
        t = await self.w.wait_level(name, level, since + limit - self.w.now + EPS)
        if t is None:
            self.w.fail(f"{what}: {name} not {level} within {limit / US:.0f} us")
        self.seen.setdefault(what, []).append((t - since) / US)
        return t

    async def steady(self, ns, what, **levels):
        """wait, and nothing may change meanwhile"""
        t0 = self.w.now
        e = await self.w.edge(["TIP", "RING"], "any", ns)
        if e:
            self.w.fail(f"{what}: {e[0]} changed {(e[1] - t0) / US:.2f} us after, too early")
        for n, v in levels.items():
            if self.w.level(n) != v:
                self.w.fail(f"{what}: {n} is not {v}")

    async def send_bit(self, bit, hang=None):
        w, a = self.w, "RING" if bit else "TIP"
        b = OTHER[a]
        w.drive(a, 0)
        t = w.now
        if hang == "both at once":
            await w.delay(self.r.choice((0, 0, 100, 1 * US)))
            had = w.level(b)
            w.drive(b, 0)
            return w.now if had else None
        await self.expect(b, 0, 50 * US, "step 2", t)
        self.pulls += 1
        t = w.now
        if hang == "one":
            return t
        if hang == "both":
            await w.delay(self.r.uniform(0, 80 * MS))
            w.drive(b, 0)
            return t
        await self.steady(self.step(), "before step 3", **{a: 0, b: 0})
        if hang == "the other":                     # lets go of its wire, but holds the chip's
            w.drive(b, 0)
            w.drive(a, 1)
            return w.now
        w.drive(a, 1)
        t = w.now
        await self.expect(b, 1, 50 * US, "step 4", t)
        if not w.level(a):
            w.fail("the chip pulls the sender's wire")
        self.high = w.now

    async def recv_bit(self, first, hang=None):
        w = self.w
        limit = 5 * MS if first else 200 * US
        if not (w.level("TIP") and w.level("RING")):
            w.fail("a wire is low before the chip's bit")
        e = await w.edge(["TIP", "RING"], "fall", self.high + limit - w.now + EPS)
        if e is None:
            w.fail(f"no bit from the chip within {limit / US:.0f} us")
        a, t = e
        b = OTHER[a]
        self.pulls += 1
        self.seen.setdefault("first bit" if first else "gap", []).append((t - self.high) / US)
        w.check(t - self.high >= 5 * US - EPS, f"only {(t - self.high) / US:.2f} us high before the chip's bit")
        if hang == "no ack":
            return t
        await self.steady(self.step(), "before the acknowledge", **{a: 0, b: 1})
        w.drive(b, 0)
        t = w.now
        if hang == "both":
            w.drive(a, 0)
            return t
        t = await self.expect(a, 1, 50 * US, "step 3", t)
        if hang == "one":
            return t
        await self.steady(self.step(), "before step 4", **{a: 1, b: 0})
        w.drive(b, 1)
        self.high = w.now
        w.check(w.level(b) == 1, "the chip pulls both wires")
        return int(a == "RING")

    # ---- a hang
    async def hung(self, last):
        """The last change was at `last`; my side stays as it is"""
        w = self.w
        await w.until(last + 90 * MS)
        for n in SIGNALS:                            # a wire that the chip holds: let go between 90 and 110 ms
            d = w.chip_drives(n)[-1]
            held = [x for x in w.chip_drives(n) if last < x[0] < last + 90 * MS and x[0] > last + 60 * US]
            w.check(not held, f"{n}: the chip moved it during the hang, {held}")
        before = {n: w.chip_drives(n)[-1][1] for n in SIGNALS}
        stay = self.r.choice((112 * MS, self.r.uniform(112 * MS, 260 * MS)))
        await w.until(last + 110 * MS)
        for n in SIGNALS:
            log = w.chip_drives(n, last + 90 * MS)
            w.check(w.chip_drives(n)[-1][1] is None, f"{n}: still held 110 ms after the last change")
            w.check(len(log) == (before[n] == 0), f"{n}: {log} between 90 and 110 ms")
        await w.until(last + stay)
        t = w.now
        mine = [n for n in SIGNALS if not w.level(n)]
        for n in mine:
            w.drive(n, 1)
        for n in SIGNALS:
            w.check(not w.chip_drives(n, last + 110 * MS), f"{n}: the chip pulled after it gave up")
            w.check(w.level(n) == 1, f"{n} is low after the hang")
        self.high = t if mine else last
        if mine:
            await w.delay(self.r.choice((1 * MS, self.r.uniform(1 * MS, 5 * MS))))

    # ---- packets
    async def send_bytes(self, data, hang=None):
        """hang: (number of the bit, kind)"""
        n = 0
        for byte in data:
            for i in range(8):
                kind = hang[1] if hang and hang[0] == n else None
                if kind == "gap":
                    return await self.hung(self.high)
                if n:
                    await self.w.until(self.high + self.gap())
                if not (self.w.level("TIP") and self.w.level("RING")):
                    self.w.fail("the chip pulls a wire between my bits")
                t = await self.send_bit(byte >> i & 1, kind)
                if kind:
                    if t is None:
                        self.pulls += 1
                        t = self.w.now
                    elif kind == "both at once":
                        self.free_pull += 1
                    return await self.hung(t)
                n += 1

    async def recv_bytes(self, want, what, hang=None):
        got, n = [], 0
        self.w.note(f"expects {what}{f', hangs at bit {hang}' if hang else ''}")
        for _ in want:
            v = 0
            for i in range(8):
                kind = hang[1] if hang and hang[0] == n else None
                b = await self.recv_bit(n == 0, kind)
                if kind:
                    return await self.hung(b)
                v |= b << i
                n += 1
            got.append(v)
            if got != want[:len(got)]:
                self.w.fail(f"{what}: got {bytes(got).hex(' ')}, should begin {bytes(want).hex(' ')}")

    async def rest(self):
        """the pause before a packet of mine, or nothing for a while"""
        await self.quiet(self.high + self.pause())

    async def quiet(self, until):
        if until > self.w.now:
            await self.steady(until - self.w.now, "nothing to answer", TIP=1, RING=1)

    def count(self):
        n = sum(1 for s in SIGNALS for t, v in self.w.chip_drives(s) if v == 0)
        self.w.check(self.pulls <= n <= self.pulls + self.free_pull, f"the chip pulled {n} times, should be {self.pulls}")

    # ---- what a computer wants
    def junk(self):
        return [self.r.choice((0, 1, 4, 255, self.r.randrange(256))) for _ in range(2)]

    def data_packet(self, mid=0x23, good=True):
        n = self.r.choice((1, 32, self.r.randint(1, 32)))
        kind = self.r.randrange(4)
        d = [255] * n if kind == 0 else [0] * n if kind == 1 else [self.r.randrange(256) for _ in range(n)]
        s = sum(d) & 0xFFFF
        if not good:
            s ^= self.r.choice((1 << self.r.randrange(16), 0x100, 0x8000, self.r.randrange(1, 65536), (s & 255) << 8 ^ s & 255 or 1))
        return [mid, 0x15, n, 0] + d + [s & 255, s >> 8]

    def foreign(self):
        mid = self.r.choice((0x02, 0x82, 0x73, 0x22, 0xA3, 0x33, 0x00, 0xFF, 0x63))
        cmd = self.r.choice((0x68, 0x2D, 0x09, 0x15, 0x56, 0x5A, 0x15))
        if cmd == 0x15:
            return self.data_packet(mid, self.r.random() < 0.5)
        return [mid, cmd] + self.junk()

    async def packet(self, data, hang=None):
        await self.rest()
        self.w.note(f"computer: {bytes(data).hex(' ')}{f', hangs at bit {hang}' if hang else ''}")
        await self.send_bytes(data, hang)

    async def maybe_foreign(self, p):
        while self.r.random() < p:
            await self.packet(self.foreign())

    async def ack(self, hang=None):
        await self.recv_bytes([0x73, 0x56, 0, 0], "ACK", hang)

    async def ready(self):
        await self.packet([0x23, 0x68] + self.junk())
        await self.ack()

    async def data(self, good):
        await self.packet(self.data_packet(good=good))
        await self.recv_bytes([0x73, 0x56 if good else 0x5A, 0, 0], "answer to DATA")

    def version_packet(self, v):
        s = sum(v) & 0xFFFF
        return [0x73, 0x15, 11, 0] + v + [s & 255, s >> 8]

    async def version(self, v, p=0.0, errs=0):
        await self.packet([0x23, 0x2D] + self.junk())
        await self.ack()
        await self.maybe_foreign(p)
        await self.packet([0x23, 0x09] + self.junk())
        await self.ack()
        for i in range(errs + 1):
            await self.recv_bytes(self.version_packet(v), "version")
            await self.maybe_foreign(p)
            await self.packet([0x23, 0x5A if i < errs else 0x56] + self.junk())

    async def end(self):
        await self.quiet(self.high + 7 * MS)
        self.count()
        self.w.note("us: " + ", ".join(f"{k} {min(v):.2f} to {max(v):.2f}" for k, v in self.seen.items()))


def new_version(w):
    k = w.rng.randrange(4)
    return [255] * 11 if k == 0 else [2, 0x16, 1, 0, 0, 3, 9, 1, 0, 0, 0] if k == 1 else [w.rng.randrange(256) for _ in range(11)]


STYLES = ("fastest", "slowest", "fast", "extremes", "mixed", "slow moments")


def everything(style):
    async def run(w):
        c = Computer(w, style)
        await w.delay(w.rng.choice((0, 30 * US)))
        v = None
        for _ in range(w.rng.randint(3, 6) if style in ("fastest", "fast") else 2):
            k = w.rng.randrange(8)
            if k == 0:
                await c.ready()
            elif k == 1:
                await c.data(True)
            elif k == 2:
                await c.data(False)
            elif k == 3:
                await c.packet(c.foreign())
            else:
                if v is None or w.rng.random() < 0.5:
                    v = new_version(w)
                    await w.host("set_version", list(v))
                    c.count()
                    c.high = max(c.high, w.now - 20 * US)
                await c.version(v, w.rng.choice((0, 0.5)), w.rng.choice((0, 0, 1, 2)))
        await c.end()
    return run


def hang(where, kind, style="fast"):
    async def run(w):
        c = Computer(w, style)
        v = new_version(w)
        await w.host("set_version", list(v))
        c.high = w.now - 20 * US
        for _ in range(w.rng.choice((1, 1, 2))):
            c.slow_left = 0
            if where == "rx":
                p = w.rng.choice((lambda: [0x23, w.rng.choice((0x68, 0x2D))] + c.junk(), lambda: c.data_packet(good=w.rng.random() < .5), c.foreign))()
                n = len(p) * 8
                lo = 1 if kind == "gap" else 0
                bit = w.rng.choice((lo, n - 1, 8, n - 16, w.rng.randrange(lo, n)))
                if w.rng.random() < 0.4:                # in the middle of a version exchange
                    await c.packet([0x23, 0x2D] + c.junk())
                    await c.ack()
                    if w.rng.random() < 0.5:
                        p = [0x23, 0x09, 0, 0]
                        bit = min(bit, 31)
                await c.packet(p, (bit, kind))
            else:
                k = w.rng.randrange(4)
                bit = w.rng.choice((0, 31, w.rng.randrange(32)))
                if k == 0:
                    await c.packet([0x23, 0x68] + c.junk())
                    await c.ack((bit, kind))
                elif k == 1:
                    await c.packet(c.data_packet(good=False))
                    await c.recv_bytes([0x73, 0x5A, 0, 0], "ERR", (bit, kind))
                else:
                    await c.packet([0x23, 0x2D] + c.junk())
                    await c.ack()
                    await c.packet([0x23, 0x09] + c.junk())
                    if k == 2:
                        await c.ack((bit, kind))
                    else:
                        await c.ack()
                        await c.recv_bytes(c.version_packet(v), "version", (w.rng.choice((0, 135, w.rng.randrange(136))), kind))
            # the chip has given up; now it has to be like new
            c.high = min(c.high, w.now - 20 * MS) if w.rng.random() < .7 else c.high
            k = w.rng.randrange(4)
            if k == 0:
                await c.ready()
            elif k == 1:
                await c.data(w.rng.random() < .5)
            elif k == 2:
                await c.packet(c.foreign())
            else:
                await c.version(v, 0, w.rng.randrange(2))
        await c.end()
    return run


async def edge_of_patience(w):
    """every step once 84.9 ms long, one after the other, in a short exchange"""
    c = Computer(w, "fast")
    c.slow_left, c.slow_p = 2, 0.12
    await c.ready()
    await w.delay(w.rng.choice((95, 105, 300)) * MS)     # at rest nothing hangs
    await c.data(True)
    c.slow_left = 1
    await c.data(False)
    await c.end()


SCENARIOS = {s: (everything(s), 20_000_000) for s in STYLES}
SCENARIOS["edge of patience"] = (edge_of_patience, 5_000_000)
for _k in ("gap", "one", "both", "both at once", "the other"):
    SCENARIOS[f"hang, computer sends: {_k}"] = (hang("rx", _k), 5_000_000)
for _k in ("no ack", "one", "both"):
    SCENARIOS[f"hang, chip sends: {_k}"] = (hang("tx", _k), 5_000_000)
SCENARIOS["hang, slower computer"] = (hang("rx", "one", "mixed"), 5_000_000)
