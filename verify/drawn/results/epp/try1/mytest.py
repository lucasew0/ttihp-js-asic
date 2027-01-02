"""My judge for TASK.md: an EPP peripheral that keeps to the page (and, when told so, is stuck), and a strict look at the wires."""
AD = [f"AD{i}" for i in range(8)]
OUTS = ["nWRITE", "nDATASTB", "nADDRSTB", "nRESET"]
SIGNALS = {**{a: "io" for a in AD}, **{o: "out" for o in OUTS}, "nWAIT": "in", "nINTR": "in"}
IDLE = {"nWAIT": 0, "nINTR": 1}
NEVER = 100_000


def at(trace, t, first):
    """value of a trace [(ns, value)] at time t (a change at t counts)"""
    v = first
    for u, x in trace:
        if u > t:
            break
        v = x
    return v


def changes(trace, a, b):
    """real changes strictly between a and b: an entry that repeats the value is none"""
    out, v = [], "nothing yet"
    for u, x in trace:
        if x != v and a < u < b:
            out.append((u, x))
        v = x
    return out


class Peripheral:
    def __init__(self, w, mode):
        self.w, self.mode, self.log = w, mode, []
        self.regs, self.addr = {}, 0
        self.rest_from = 0.0
        w.start(self.interrupts())

    async def interrupts(self):
        r = self.w.rng
        while True:
            await self.w.delay(r.choice([30, 300, 3000, 30000]) * r.uniform(0.5, 1.5))
            self.w.drive("nINTR", r.randrange(2))

    def time(self, low=20.0):
        r, m = self.w.rng, self.mode
        if m == "mix":
            m = r.choice(["fast", "slow", "log", "flat", "pc"])
        return {"fast": low, "slow": 9500.0, "log": max(low, 20 * 475 ** r.random()), "flat": r.uniform(low, 9500), "pc": r.uniform(max(low, 100), 700)}[m]

    def put(self, byte):
        for i, a in enumerate(AD):
            self.w.drive(a, byte >> i & 1)

    def let_go(self):
        for a in AD:
            self.w.release(a)

    async def read_lines(self, value, ans):
        """garbage, then the byte from at least 50 ns before nWAIT rises on"""
        w, r = self.w, w_rng(self.w)
        end = w.now + ans - r.choice([50.0, 50.0, r.uniform(50, ans)])
        if r.random() < 0.7 and end - w.now > 2:
            await w.delay(1)
            self.put(value ^ 0xFF)
            while end - w.now > 200 and r.random() < 0.8:
                await w.delay(r.uniform(10, 190))
                self.put(r.randrange(256))
        await w.until(max(end, w.now))
        self.put(value)

    async def command(self, name, *args, fault=None, where=0):
        """give the command, answer it, look at every rule. fault: None, 'begin', 'answer', 'end' in the cycle `where`"""
        w, r = self.w, self.w.rng
        write, strobe = name.startswith("write"), "nADDRSTB" if "address" in name else "nDATASTB"
        if name == "write_data":
            data = list(args[0])
        elif name == "write_address":
            data = [args[0]]
        else:
            data = [r.choice([0, 255, r.randrange(256), r.randrange(256)]) for _ in range(1 if name == "read_address" else args[0])]
        if fault == "begin":
            w.drive("nWAIT", 1)
        t0 = w.now
        self.check_rest(self.rest_from, t0)
        task = w.host(name, *args)
        if fault == "begin":
            result = await task
            w.check(result == "timeout", f"{name}: stuck high gives {result}")
            w.check(w.now - t0 >= 10_000, "gave up at once")
            self.finish(t0, t0, name)
            return
        last_end = None
        for k, value in enumerate(data):
            got = await w.edge(["nDATASTB", "nADDRSTB"], "fall", 12_000 if k else 4_900_000)
            if got is None:
                return w.fail(f"{name}: no strobe for cycle {k} of {len(data)}")
            s, tf = got
            w.check(s == strobe, f"{name}: wrong strobe {s}")
            w.check(w.level("nDATASTB") + w.level("nADDRSTB") == 1, "both strobes low")
            w.check(w.level("nWAIT") == 0, "strobe while nWAIT is high")
            if last_end is not None:
                w.check(0 <= tf - last_end <= 10_000, f"{tf - last_end:.0f} ns between cycles")
            if fault == "answer" and where == k:
                if not write and r.random() < 0.5:
                    self.put(r.randrange(256))
                tr = await w.rise(s, 13_000)
                if not write:
                    self.let_go()
                if tr is None:
                    return w.fail("strobe never ends")
                w.check(10_000 <= tr - tf <= 12_000, f"timeout after {tr - tf:.0f} ns")
                self.cycle(tf, tr, tr, s, write, value)
                break
            ans = self.time(20.0 if write else 51.0)
            if write:
                await w.delay(ans)
                seen = sum(w.level(a) << i for i, a in enumerate(AD))
                w.check(seen == value, f"wrote {seen:#x}, should be {value:#x}")
            else:
                await self.read_lines(value, ans)
                await w.until(tf + ans)
            w.check(w.level(s) == 0, "strobe rose before nWAIT")
            w.drive("nWAIT", 1)
            tw = w.now
            tr = await w.rise(s, 11_000)
            if tr is None:
                return w.fail("strobe does not rise after nWAIT")
            w.check(0 <= tr - tw <= 10_000, f"strobe rises {tr - tw:.0f} ns after nWAIT")
            back = self.time()
            if not write:
                self.put(value ^ 0xFF) if r.random() < 0.7 else self.let_go()
            if fault == "end" and where == k:
                await w.delay(min(back, 15) if not write else 0)
                self.let_go()
                other = await w.edge(OUTS + [], "any", 10_000 - (w.now - tr))      # nothing may move for 10 us
                w.check(other is None, f"{other} moved before the chip may give up")
                self.cycle(tf, tr, tr + 10_000, s, write, value)
                break
            if not write:
                await w.delay(r.uniform(0, back - 1))
                self.let_go()
            await w.until(tr + back)
            w.drive("nWAIT", 0)
            last_end = w.now
            self.cycle(tf, tr, last_end, s, write, value)
        gave = w.now
        result = await task
        want = "timeout" if fault else "ok" if write else data[0] if name == "read_address" else data
        w.check(result == want and type(result) is type(want), f"{name}{args} gives {result}, should be {want} (fault {fault})")
        w.check(w.now - t0 <= 5_000_000, "more than 5 ms")
        self.finish(t0, gave, name)

    def cycle(self, tf, tr, end, strobe, write, value):
        """from the fall of the strobe to `end` the wires stay as the cycle wants them"""
        w = self.w
        self.log.append((tf, tr, strobe))
        for o in OUTS:
            want = 1 if o not in ("nWRITE", strobe) else int(not write) if o == "nWRITE" else 0
            tr_ = w.chip_drives(o, 0)
            w.check(at(tr_, tf, None) == want, f"{o} is {at(tr_, tf, None)} at the strobe")
            moved = changes(tr_, tf, end)
            w.check(moved == ([(tr, 1)] if o == strobe and tr < end else []), f"{o} moved in a cycle: {moved}, {tf}..{end}")
        for i, a in enumerate(AD):
            tr_ = w.chip_drives(a, 0)
            want = value >> i & 1 if write else None
            w.check(at(tr_, tf, None) == want, f"{a}: chip drives {at(tr_, tf, None)} at the strobe, should be {want}")
            w.check(not changes(tr_, tf, end), f"{a} changed in a cycle {changes(tr_, tf, end)}")

    def finish(self, t0, gave, name):
        """the command has given its result"""
        w = self.w
        for s in ("nDATASTB", "nADDRSTB"):
            falls = [t for t, v in w.edges(s, 0) if v == 0 and t >= t0]
            w.check(falls == [t for t, _, x in self.log if x == s and t >= t0], f"{s}: other strobes than wanted {falls}")
        if name.startswith("read") or gave == t0:
            w.check(not changes(w.chip_drives("nWRITE", 0), t0, w.now + 1), "nWRITE moves in a read or before the beginning")
            w.check(not [e for a in AD for e in changes(w.chip_drives(a, 0), t0, w.now + 1)], "chip drives in a read or before the beginning")
        self.rest_from = w.now
        self.check_rest(w.now, w.now)

    def check_rest(self, a, b):
        w = self.w
        for n in OUTS + AD:
            tr = w.chip_drives(n, 0)
            want = 1 if n in OUTS else None
            w.check(at(tr, a, None) == want, f"{n} at rest: {at(tr, a, None)}")
            w.check(not changes(tr, a, b + 0.01), f"{n} moves at rest: {changes(tr, a, b + 0.01)}")

    async def rest(self, ns):
        await self.w.delay(ns)
        self.check_rest(self.rest_from, self.w.now)


def w_rng(w):
    return w.rng


def bytes_(r, n):
    k = r.randrange(5)
    return [[r.randrange(256) for _ in range(n)], [i * 17 & 255 for i in range(n)], [255 * (i & 1) for i in range(n)], [0] * n, [1 << r.randrange(8) for _ in range(n)]][k]


def random_command(r):
    k = r.randrange(4)
    n = r.choice([1, 2, 3, 4, 5, 6, 15, 16, r.randint(1, 16)])
    return [("write_address", r.randrange(256)), ("read_address",), ("write_data", bytes_(r, n)), ("read_data", n)][k]


def good(mode, pause):
    async def run(w):
        p = Peripheral(w, mode)
        for _ in range(8):
            await p.command(*random_command(w.rng))
            if pause:
                await p.rest(w.rng.choice([1, 100, 5_000, 50_000, 400_000]))
    return run


async def block(w):
    p = Peripheral(w, w.rng.choice(["fast", "slow", "mix"]))
    await p.command("write_address", w.rng.randrange(256))
    await p.command("write_data", bytes_(w.rng, 16))
    await p.command("write_address", w.rng.randrange(256))
    await p.command("read_data", 16)
    await p.command("read_address")
    await p.rest(50_000)


def faults(kind):
    async def run(w):
        r = w.rng
        p = Peripheral(w, r.choice(["fast", "slow", "mix"]))
        for _ in range(4):
            if r.random() < 0.5:
                await p.command(*random_command(r))
            c = random_command(r)
            n = len(c[1]) if c[0] == "write_data" else c[1] if c[0] == "read_data" else 1
            await p.command(*c, fault=kind or r.choice(["begin", "answer", "end"]), where=r.choice([0, n - 1, r.randrange(n)]))
            if r.random() < 0.5:                        # stuck some time longer, perhaps in the next command too
                await p.rest(r.choice([10, 1000, 30_000, 300_000]))
            if w.level("nWAIT") and r.random() < 0.4:
                await p.command(*random_command(r), fault="begin")
            w.drive("nWAIT", 0)
            if r.random() < 0.3:
                await p.rest(r.choice([20, 1000, 30_000]))
            await p.command(*random_command(r))
    return run


SCENARIOS = {f"{m}, {'pauses' if p else 'at once'}": (good(m, p), 80_000) for m in ("fast", "slow", "mix") for p in (0, 1)}
SCENARIOS["block"] = (block, 30_000)
for f in ("begin", "answer", "end", None):
    SCENARIOS[f"stuck: {f or 'any'}"] = (faults(f), 80_000)
