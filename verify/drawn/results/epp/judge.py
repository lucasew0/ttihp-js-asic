"""Judge for the host (controller) side of IEEE 1284 EPP. The partner here is the peripheral. All rules checked stand in TASK.md."""

AD = [f"AD{i}" for i in range(8)]
STROBES = {"data": "nDATASTB", "address": "nADDRSTB"}
OUTS = ["nWRITE", "nDATASTB", "nADDRSTB", "nRESET"]

SIGNALS = {**{n: "io" for n in AD}, **{n: "out" for n in OUTS}, "nWAIT": "in", "nINTR": "in"}
IDLE = {"nWAIT": 0, "nINTR": 1}

ANSWER_MIN, ANSWER_MAX = 20, 9_500          # ns, the peripheral's answer on nWAIT
VALID = 50                                  # ns, read data valid before nWAIT rises
REACT_MAX = 10_000                          # ns, the chip's answer to an edge of nWAIT
GIVE_UP = (10_000, 12_000)                  # ns, strobe low without an answer
RESULT_MAX = 5_000_000                      # ns, a command's result
EPS = 0.01                                  # ns, for rounding of floats only; 1 ns where two things may fall on the same moment


class Cycle:
    def __init__(self, kind, write, value, fault=None):
        self.kind, self.write, self.value, self.fault = kind, write, value, fault     # fault: None, "silent", "stuck"
        self.name = f"{kind} {'write' if write else 'read'}"


class Peripheral:
    def __init__(self, w, speed):
        self.w, self.speed = w, speed
        self.plan, self.total, self.busy, self.last_end = [], 0, False, None
        self.rest_since = 0.0
        self.check_rest("before the first command")
        w.start(self.listen())
        w.start(self.interrupts())

    def answer(self, least=ANSWER_MIN):
        """A time for the next answer on nWAIT"""
        r, s = self.w.rng, self.speed
        if s == "mixed":
            s = r.choice(["quick", "quick", "usual", "usual", "slow", "limit"])
        lo, hi = {"quick": (ANSWER_MIN, 125), "usual": (125, 1_500), "slow": (1_500, 9_000), "limit": (9_000, ANSWER_MAX)}[s]
        if r.random() < 0.1:
            return max(least, lo if r.random() < 0.5 else hi)
        return max(least, r.uniform(lo, hi))

    async def interrupts(self):
        """nINTR means nothing to the chip, and it moves whenever it likes"""
        w = self.w
        while True:
            await w.delay(w.rng.uniform(1_000, 150_000))
            w.drive("nINTR", 0)
            await w.delay(w.rng.uniform(500, 20_000))
            w.drive("nINTR", 1)

    # ------------------------------------------------------------------------------------------------ looking at the chip
    def ad_driven(self):
        return [n for n in AD if self.w.chip_drives(n)[-1][1] is not None]

    def check_rest(self, when):
        w = self.w
        for n in OUTS:
            w.check(w.level(n) == 1 and w.chip_drives(n)[-1][1] == 1, f"{when}: {n} should be driven high at rest, it is "
                    f"{'not driven' if w.chip_drives(n)[-1][1] is None else w.level(n)}")
        d = self.ad_driven()
        w.check(not d, f"{when}: the chip should have let go of AD0-AD7, it drives {', '.join(d)}")
        self.rest_since = w.now

    def check_still(self):
        """Nothing may have moved since the last command's result"""
        for n in OUTS + AD:
            ev = [e for e in self.w.chip_drives(n) if e[0] > self.rest_since + EPS]
            self.w.check(not ev, f"{n} moved while no command was under way")

    def check_held(self, c, since, until, what):
        """nWRITE and the chip's side of AD may not change in between"""
        for n in ["nWRITE"] + AD:
            ev = [e for e in self.w.chip_drives(n) if since + EPS < e[0] < until - EPS]
            if ev:
                self.w.check(False, f"{c.name}: {n} should stay as it is {what}, but the chip changed it to "
                             f"{'undriven' if ev[0][1] is None else ev[0][1]} {ev[0][0] - since:.0f} ns after the strobe fell")
                return

    # ------------------------------------------------------------------------------------------------------- the wires
    async def listen(self):
        w, both = self.w, list(STROBES.values())
        while True:
            left = REACT_MAX + 1 if self.last_end is not None and self.plan else None
            got = await w.edge(both, "fall", left)
            if got is None:
                w.fail(f"{self.plan[0].name}: the next strobe of the same command should fall at most {REACT_MAX} ns after nWAIT went low; it did not")
            await self.cycle(*got)

    async def cycle(self, strobe, fell):
        w = self.w
        other = [s for s in STROBES.values() if s != strobe][0]
        if not self.plan:
            w.fail(f"{strobe} fell, but no cycle was to come" + (f" (the command had {self.total})" if self.total else ""))
        c = self.plan.pop(0)
        self.busy = True
        number = self.total - len(self.plan)
        c.name = f"cycle {number} of {self.total}, {c.name}"
        if w.level("nWAIT"):
            w.fail(f"{c.name}: {strobe} fell while nWAIT was high")
        if w.level(other) == 0:
            w.fail(f"{c.name}: both strobes are low")
        if strobe != STROBES[c.kind]:
            w.fail(f"{c.name}: {STROBES[c.kind]} should fall, {strobe} did")
        if w.level("nWRITE") != (0 if c.write else 1):
            w.fail(f"{c.name}: nWRITE should be {0 if c.write else 1} when the strobe falls, it is {w.level('nWRITE')}")
        driven = self.ad_driven()
        if c.write:
            got = sum(w.level(n) << i for i, n in enumerate(AD))
            w.check(len(driven) == 8, f"{c.name}: the chip should drive all of AD0-AD7 when the strobe falls, it drives {driven or 'none'}")
            w.check(got == c.value, f"{c.name}: AD should be {c.value:#04x} when the strobe falls, it is {got:#04x}")
        else:
            w.check(not driven, f"{c.name}: the chip should have let go of AD0-AD7 when the strobe falls, it drives {', '.join(driven)}")

        if c.fault == "silent":
            up = await w.rise(strobe, GIVE_UP[1] + 1)
            if up is None:
                w.fail(f"{c.name}: nWAIT stayed low; {strobe} should rise {GIVE_UP[0]} to {GIVE_UP[1]} ns after its fall, it is still low")
            w.check(up - fell >= GIVE_UP[0] - EPS, f"{c.name}: nWAIT stayed low; {strobe} should rise {GIVE_UP[0]} to {GIVE_UP[1]} ns after its fall, "
                    f"it rose after {up - fell:.0f} ns")
            self.check_held(c, fell, up, "until the strobe rises")
            self.finish(c, other, fell)
            return

        # the answer: nWAIT high, with valid data if it is a read
        wait = self.answer(ANSWER_MIN if c.write else VALID + 20)
        steps = [(wait, None)]
        if not c.write:
            valid = wait - (VALID if w.rng.random() < 0.5 else w.rng.uniform(VALID, wait))
            steps = [(valid, c.value), (wait, None)]
            if valid > 20 and w.rng.random() < 0.8:                       # lines that have not settled yet
                steps.insert(0, (w.rng.uniform(0, valid), c.value ^ w.rng.randrange(1, 256)))
        for at, value in steps:
            up = await w.rise(strobe, max(0.0, fell + at - w.now))
            if up is not None:
                w.fail(f"{c.name}: {strobe} rose {up - fell:.0f} ns after its fall, while nWAIT was still low (it would have risen after {wait:.0f} ns)")
            if value is not None:
                self.put(value)
        w.drive("nWAIT", 1)
        high = w.now
        up = await w.rise(strobe, REACT_MAX + 1)
        if up is None:
            w.fail(f"{c.name}: {strobe} should rise at most {REACT_MAX} ns after nWAIT, it is still low")

        # the end: lines free, nWAIT low again
        if c.fault == "stuck":
            self.put(None)
            early = await w.edge(list(STROBES.values()), "fall", GIVE_UP[0] - 1)
            if early:
                w.fail(f"{c.name}: {early[0]} fell again while nWAIT was still high")
            self.check_held(c, fell, up + GIVE_UP[0], "until nWAIT is low again or the chip gives up, 10 us after the strobe rose")
            self.finish(c, other, fell)
            return
        wait = self.answer()
        free = 0.0 if c.write or w.rng.random() < 0.5 else w.rng.uniform(0, wait - 10)
        for at, act in ((free, lambda: self.put(None)), (wait, lambda: w.drive("nWAIT", 0))):
            if at:
                early = await w.edge(list(STROBES.values()), "fall", max(0.0, up + at - w.now))
                if early:
                    w.fail(f"{c.name}: {early[0]} fell again {early[1] - up:.0f} ns after the strobe rose, while nWAIT was still high")
            act()
        self.check_held(c, fell, w.now, "until nWAIT is low again")
        self.last_end = w.now
        self.finish(c, other, fell)
        w.note(f"{c.name} {c.value:#04x}: nWAIT high after {high - fell:.0f}, strobe high after {up - fell:.0f}, nWAIT low after {w.now - fell:.0f} ns")

    def put(self, value):
        for i, n in enumerate(AD):
            self.w.release(n) if value is None else self.w.drive(n, value >> i & 1)

    def finish(self, c, other, fell):
        self.w.check(not [1 for t, v in self.w.edges(other) if t >= fell and v == 0], f"{c.name}: {other} should stay high during the cycle")
        self.busy = False
        if c.fault:
            self.plan, self.last_end = [], None             # nothing more may come

    # ------------------------------------------------------------------------------------------------------ the host's side
    async def command(self, name, args, cycles, expect):
        """Give a command, play the peripheral in its cycles, and check the result and the wires after it"""
        w = self.w
        self.check_still()
        self.plan, self.total, self.last_end = list(cycles), len(cycles), None
        shown = f"{name}({', '.join(map(str, args))})"
        w.note(shown)
        state = {"done": False}

        async def guard():
            await w.delay(RESULT_MAX)
            if not state["done"]:
                w.fail(f"{shown}: no result after {RESULT_MAX // 1000} us; {self.total - len(self.plan)} of {self.total} cycles have begun")
        g, given = w.start(guard()), w.now
        got = await w.host(name, *args)
        state["done"] = True
        g.cancel()
        if self.busy:
            w.fail(f"{shown}: gave its result {got!r} before the last cycle was over")
        if self.plan:
            w.fail(f"{shown}: gave its result {got!r} after {self.total - len(self.plan)} of {self.total} cycles")
        if isinstance(got, (tuple, bytes, bytearray)):
            got = list(got)
        w.check(type(got) is type(expect) and got == expect, f"{shown}: the result should be {expect!r}, it is {got!r}")
        if not cycles:                                          # nWAIT is high: the chip waits, and nothing moves (a strobe is seen in listen)
            w.check(w.now - given >= GIVE_UP[0] - EPS, f"{shown}: nWAIT was high; the chip should wait for it for at least {GIVE_UP[0]} ns, "
                    f"the result came {w.now - given:.0f} ns after the command")
            for n in ["nWRITE"] + AD:
                w.check(not [e for e in w.chip_drives(n) if e[0] > self.rest_since + EPS], f"{shown}: {n} moved, though nWAIT was high and no cycle could begin")
        low = [e for e in w.chip_drives("nRESET") if e[0] > self.rest_since + EPS]
        w.check(not low, f"{shown}: nRESET should be driven high all the time, the chip moved it")
        self.check_rest(f"after {shown}")

    async def write_address(self, a, fault=None):
        await self.command("write_address", [a], [Cycle("address", True, a, fault)], "timeout" if fault else "ok")

    async def read_address(self, a, fault=None):
        await self.command("read_address", [], [Cycle("address", False, a, fault)], "timeout" if fault else a)

    async def write_data(self, values, fault=None, at=0):
        cycles = [Cycle("data", True, v, fault if i == at else None) for i, v in enumerate(values)]
        await self.command("write_data", [list(values)], cycles[:at + 1] if fault else cycles, "timeout" if fault else "ok")

    async def read_data(self, values, fault=None, at=0):
        cycles = [Cycle("data", False, v, fault if i == at else None) for i, v in enumerate(values)]
        await self.command("read_data", [len(values)], cycles[:at + 1] if fault else cycles, "timeout" if fault else list(values))

    async def any(self, kind=None, fault=None):
        """One command of a random kind with random contents, good or with a fault in one of its cycles"""
        r = self.w.rng
        kind = kind or r.choice(["write_address", "read_address", "write_data", "read_data"])
        if kind.endswith("address"):
            await getattr(self, kind)(r.randrange(256), fault)
        else:
            n = r.randint(2, 16) if fault else r.choice([1, 2, 16, r.randint(1, 16)])
            await getattr(self, kind)(some_bytes(r, n), fault, r.choice([0, n - 1, r.randrange(n - 1), r.randrange(n - 1)]) if fault else 0)


def some_bytes(r, n):
    """Random bytes, no two alike side by side"""
    out = []
    while len(out) < n:
        v = r.choice([0x00, 0xFF, 0x01, 0x80]) if r.random() < 0.1 else r.randrange(256)
        if not out or out[-1] != v:
            out.append(v)
    return out


def speed(w):
    return w.rng.choice(["quick", "usual", "mixed", "mixed"])


async def pause(w):
    """Between commands"""
    await w.delay(w.rng.choice([0, w.rng.uniform(0, 1_000), w.rng.uniform(1_000, 60_000)]))


async def block(w):
    p = Peripheral(w, speed(w))
    await pause(w)
    a, values = w.rng.randrange(256), some_bytes(w.rng, 16)
    await p.write_address(a)
    await p.write_data(values)
    await p.write_address(a)
    await p.read_data(values)


async def address_cycles(w):
    p = Peripheral(w, speed(w))
    r, last = w.rng, None
    for kind in ["write_address", "read_address", "read_address", r.choice(["write_address", "read_address"]), "write_address", "read_address"]:
        a = r.choice([v for v in range(256) if v != last])
        await getattr(p, kind)(a)
        last = a
        await pause(w)


async def mixture(w):
    p = Peripheral(w, speed(w))
    kinds = ["write_address", "read_address", "write_data", "read_data", "register that changes"]
    w.rng.shuffle(kinds)
    for k in kinds:
        if k == "register that changes":                        # as many bytes as were written, but other ones
            n = w.rng.randint(1, 16)
            await p.write_data(some_bytes(w.rng, n))
            await p.read_data(some_bytes(w.rng, n))
            await p.read_data(some_bytes(w.rng, n))
        else:
            await p.any(k)
        await pause(w)


async def slow_peripheral(w):
    p = Peripheral(w, "limit")
    r = w.rng
    await p.write_address(r.randrange(256))
    await p.write_data(some_bytes(r, r.randint(3, 16)))
    await p.read_data(some_bytes(r, r.randint(3, 16)))
    await p.read_address(r.randrange(256))


async def no_answer(w):
    p = Peripheral(w, speed(w))
    kinds = ["write_address", "read_address", "write_data", "read_data"]
    w.rng.shuffle(kinds)
    for k in kinds:
        if w.rng.random() < 0.5:
            await p.any()
        await p.any(k, "silent")
        await pause(w)
    await p.any(kinds[0])
    await p.any()


async def stuck_busy(w):
    p = Peripheral(w, speed(w))
    kinds = ["write_address", "read_address", "write_data", "read_data"]
    w.rng.shuffle(kinds)
    for k in kinds:
        await p.any(k, "stuck")
        if w.rng.random() < 0.7:                                # nWAIT is still high: this one may not even begin
            await pause(w)
            r = w.rng
            name, args = r.choice([("write_address", [r.randrange(256)]), ("read_address", []), ("write_data", [some_bytes(r, 3)]), ("read_data", [3])])
            await p.command(name, args, [], "timeout")
        await w.delay(w.rng.uniform(0, 5_000))
        w.drive("nWAIT", 0)
        await w.delay(w.rng.uniform(1_000, 20_000))
        await p.any()


SCENARIOS = {
    "block": (block, 21_000),
    "address cycles": (address_cycles, 31_000),
    "mixture": (mixture, 36_000),
    "slow peripheral": (slow_peripheral, 21_000),
    "no answer": (no_answer, 51_000),
    "stuck busy": (stuck_busy, 61_000),
}
