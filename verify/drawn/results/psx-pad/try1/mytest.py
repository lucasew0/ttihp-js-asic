"""My own judge for TASK.md. A Partner clocks exchanges and writes down what it did; verify() then goes through
everything that the chip did with DAT and ACK since the start, with every limit of the page."""
SIGNALS = {"ATT": "in", "CLK": "in", "CMD": "in", "DAT": "od", "ACK": "od"}
IDLE = {"ATT": 1, "CLK": 1, "CMD": 1}


class Partner:
    """speed: 'fast', 'slow', 'mixed' or None (drawn per instance)"""

    def __init__(self, w, speed=None):
        self.w, self.r = w, w.rng
        self.speed = speed or self.r.choice(["fast", "slow", "mixed", "skew"])
        self.log = []               # exchanges: dict(fall, rise, bytes=[(cmd, [falls], [rises])], ...)
        self.cmds = []              # [value, called, done]
        self.last_clk = self.att_rise = -1e9
        self.acks_by_others = []

    # ---- host
    def set(self, value):
        rec = [value, self.w.now, None]
        self.cmds.append(rec)

        async def run():
            await self.w.host("set_buttons", value)
            rec[2] = self.w.now
        return self.w.start(run())

    # ---- wires
    def phase(self, low):
        s = self.speed
        return {"fast": 1800, "slow": 2200, "skew": 1800 if low else 2200}.get(s) or self.r.uniform(1800, 2200)

    async def byte(self, value, ex=None, bits=8, other=None):
        """other: a byte that somebody else sends on DAT"""
        w, r = self.w, self.r
        falls, rises, got = [], [], 0
        rec = [value, falls, rises, None]
        if ex is not None:
            ex["bytes"].append(rec)
        for i in range(bits):
            w.drive("CLK", 0)
            falls.append(w.now)
            low = self.phase(True)
            lag = r.choice([0, 500, r.uniform(0, 500)])
            o = r.uniform(0, 900)
            if other is not None:
                w.drive("DAT", other >> i & 1) if o < 50 else None
            await w.delay(lag)
            w.drive("CMD", value >> i & 1)
            await w.delay(max(0, 1000 - lag))
            if other is not None:
                w.drive("DAT", other >> i & 1)
            await w.delay(low - max(lag, 1000))
            w.drive("CLK", 1)
            rises.append(w.now)
            got |= w.level("DAT") << i
            self.last_clk = w.now
            if i < 7 and i < bits - 1:
                await w.delay(self.phase(False))
        await w.delay(1000)
        if bits == 8:
            w.drive("CMD", r.randrange(2))      # means nothing from here on
        if other is not None and r.random() < .7:
            w.release("DAT")
        rec[3] = got
        return got

    async def select(self, gap=None, lead=None):
        w, r = self.w, self.r
        gap = 20_000 if gap is None else gap
        t = max(self.att_rise + gap, self.last_clk + 10_000)
        if t > w.now:
            await w.until(t)
        w.drive("ATT", 0)
        ex = dict(fall=w.now, rise=None, bytes=[])
        self.log.append(ex)
        await w.delay(lead if lead is not None else r.choice([10_000, r.uniform(10_000, 15_000), r.uniform(10_000, 200_000)]))
        return ex

    async def deselect(self, ex, wait=0):
        """wait: after now; but CLK has been high for 1 us at least"""
        await self.w.until(max(self.w.now + wait, self.last_clk + 1000))
        self.w.release("DAT"); self.w.release("ACK")
        self.w.drive("ATT", 1)
        self.att_rise = ex["rise"] = self.w.now

    async def ack(self):
        """wait for the pulse as the PlayStation does; then the pause before the next byte"""
        w, r = self.w, self.r
        f = await w.wait_level("ACK", 0, self.last_clk + 100_000 - w.now)
        if f is None:
            w.fail("no /ACK within 100 us")
            return
        if await w.rise("ACK", 20_001) is None:
            w.fail("/ACK stays low")
        await w.delay(r.choice([2000, 2000, r.uniform(2000, 5000), r.uniform(2000, 60_000)]))

    async def exchange(self, gap=None, lead=None, stop=None, tail=None):
        """a whole read; stop: (byte, bits, extra ns) breaks it off there"""
        w, r = self.w, self.r
        ex = await self.select(gap, lead)
        got = []
        for n in range(5):
            if stop and stop[0] == n:
                if stop[1]:
                    await self.byte([1, 0x42][n] if n < 2 else r.randrange(256), ex, stop[1])
                await self.deselect(ex, stop[2])
                return ex
            v = [1, 0x42][n] if n < 2 else r.choice([0, 0, 1, 0x42, r.randrange(256)])
            got.append(await self.byte(v, ex))
            if stop and stop[0] == n + .5:
                await self.deselect(ex, stop[2])
                return ex
            if n < 4:
                await self.ack()
        ex["got"] = got
        await self.w.until(self.last_clk + 5000)
        await self.deselect(ex, tail if tail is not None else r.choice([0, r.uniform(0, 100_000)]))
        return ex

    async def pause(self):
        """between bytes that nobody need acknowledge"""
        if self.r.random() < .5:
            await self.w.until(self.last_clk + self.r.choice([5000, 5000, self.r.uniform(5000, 30_000)]))
        else:
            await self.w.until(self.last_clk + self.r.uniform(3000, 20_000))
            self.w.drive("ACK", 0)
            await self.w.delay(self.r.uniform(2000, 20_000))
            self.w.release("ACK")
            await self.w.delay(self.r.choice([2000, self.r.uniform(2000, 9000)]))

    def junk(self):
        return self.r.choice([1, 0x42, 1, 0x42, 0x81, 0, 0xFF, self.r.randrange(256)])

    async def foreign(self, first, n, gap=None, answers=True, stop_bits=8):
        """this port is selected, but for another device; or (first == 1, second wrong)"""
        ex = await self.select(gap)
        seq = list(first)
        seq += [self.junk() for _ in range(n - len(seq))]
        for i, v in enumerate(seq):
            mine = first[0] == 1 and i < 2
            last = i == n - 1
            await self.byte(v, ex, stop_bits if last else 8, other=self.r.randrange(256) if answers and not mine and i else None)
            if first[0] == 1 and i == 0:
                await self.ack()
            elif not last or self.r.random() < .5:
                await self.pause()
        await self.deselect(ex, 5000 if self.r.random() < .5 else 0)
        return ex

    async def other_port(self, n=5, stop_bits=8):
        """a whole exchange while ATT is high"""
        await self.w.until(self.att_rise + self.r.choice([20_000, self.r.uniform(20_000, 90_000)]))
        for i in range(n):
            v = [1, 0x42][i] if i < 2 else self.junk()
            await self.byte(v, None, stop_bits if i == n - 1 else 8, other=[0xFF, 0x41, 0x5A][i] if i < 3 else self.r.randrange(256))
            if i < n - 1:
                await self.pause()
        self.w.release("DAT")

    # ---- the verdict
    def allowed(self, ex):
        end = ex["rise"] or self.w.now
        before, during = 0xFFFF, []
        for v, called, done in self.cmds:
            if done is not None and done <= ex["fall"]:
                before = v
            elif called < end:
                during.append(v)
        return [before] + during

    async def verify(self, settle=130_000):
        w = self.w
        await w.delay(settle)
        dat = [(t, v == 0) for t, v in w.chip_drives("DAT", 0)]
        ack = [(t, v == 0) for t, v in w.chip_drives("ACK", 0)]
        for name in ("DAT", "ACK"):
            w.check(all(v != 1 for _, v in w.chip_drives(name, 0)), f"{name} driven high")

        def runs(d):
            out, since = [], None
            for t, low in d:
                if low and since is None:
                    since = t
                elif not low and since is not None:
                    out.append((since, t)); since = None
            if since is not None:
                out.append((since, 1e18))
            return out
        dat, ack = runs(dat), runs(ack)
        may = []                    # windows in which the chip may pull DAT at all
        want_ack = []               # [last rise, end of exchange, may be missing]
        for ex in self.log:
            end = ex["rise"]
            by = ex["bytes"]
            vals = self.allowed(ex)
            if not by or by[0][0] != 1 or len(by[0][2]) < 8:
                continue
            want_ack.append((by[0][2][7], end))
            if len(by) < 2:
                continue
            good = by[1][0] == 0x42 or len(by[1][2]) < 8
            may.append((by[1][1][0], (end if good else min(end, by[1][2][7])) + 10_000))
            if by[1][0] == 0x42 and len(by[1][2]) == 8:
                want_ack += [(b[2][7], end) for b in by[2:4] if len(b[2]) == 8]
                want_ack.append((by[1][2][7], end))
            answers = [[0x41, 0x5A, v & 255, v >> 8] for v in vals]
            ok = []
            for a in answers:
                bad = None
                for b, x in zip(by[1:5] if good else by[1:2], a):
                    for i, (f, up) in enumerate(zip(b[1], b[2])):
                        last = i == len(b[1]) - 1
                        till = up + 1000 if last else b[1][i + 1]
                        lows = [(max(s, f + 1000), min(e, till)) for s, e in dat if s < till and e > f + 1000]
                        # steady over [f + 1000, till)
                        bit = x >> i & 1
                        right = not lows if bit else lows == [(f + 1000, till)]
                        if not right and not bad:
                            bad = f"byte at {b[1][0]:.0f}: bit {i} should be {bit} (answer {a}), low {lows}"
                ok.append(bad)
            w.check(None in ok, str(ok))
            if "got" in ex:
                w.check(ex["got"] in [[0xFF] + a for a in answers], f"read {ex['got']} should be {answers}")
        for s, e in dat:
            w.check(any(a <= s and e <= b for a, b in may), f"DAT pulled from {s:.0f} to {e:.0f}, not allowed")
        want_ack.sort()
        used = set()
        for up, end in want_ack:
            hit = [p for p in ack if up <= p[0] <= max(up + 100_000, 0) and p[0] <= end + 200]
            if not hit:
                w.check(end < up + 100_000, f"no /ACK after the byte that ended at {up:.0f}")
                continue
            p = hit[0]
            used.add(p)
            w.check(up + 3000 <= p[0], f"/ACK {p[0] - up:.0f} ns after the edge")
            w.check(2000 <= p[1] - p[0] <= 20_000, f"/ACK low for {p[1] - p[0]:.0f} ns")
            w.check(p[1] <= end + 10_000, "/ACK low after ATT has risen")
        if want_ack and used:
            d = [min(p[0] - up for up, _ in want_ack if up < p[0]) for p in used]
            w.note(f"/ACK {min(d):.0f} to {max(d):.0f} ns after the edge, low for {min(e - s for s, e in used):.0f} to {max(e - s for s, e in used):.0f} ns")
        for p in ack:
            w.check(p in used, f"/ACK at {p[0]:.0f} that nobody wants")


def value(r):
    return r.choice([0, 0xFFFF, 0xBFF7, 0x00FF, 0xFF00, 1 << r.randrange(16), 0xFFFF ^ 1 << r.randrange(16)] + [r.randrange(65536)] * 5)


def simple(speed):
    async def f(w):
        p = Partner(w, speed)
        await p.exchange(lead=10_000)
        for _ in range(3):
            await p.set(value(w.rng))
            for _ in range(w.rng.randrange(1, 4)):
                await p.exchange(w.rng.choice([20_000, w.rng.uniform(20_000, 300_000)]))
        await p.verify()
    return f


async def no_command(w):
    p = Partner(w)
    for _ in range(4):
        await p.exchange()
    await p.verify()


async def closely(w):
    p = Partner(w, "fast")
    await p.set(value(w.rng))
    for _ in range(12):
        await p.exchange(20_000, 10_000, tail=0)
    await p.verify()


async def long_pause(w):
    p = Partner(w)
    await p.set(value(w.rng))
    await p.exchange()
    await w.delay(8_000_000)
    ex = await p.select(lead=3_000_000)
    got = []
    for n in range(5):
        got.append(await p.byte([1, 0x42, 255, 255, 255][n], ex))
        if n < 4:
            await p.ack()
            await w.delay(w.rng.uniform(0, 2_000_000))
    ex["got"] = got
    await p.deselect(ex, 3_000_000)
    await p.exchange()
    await p.verify()


async def commands_during(w):
    p = Partner(w)
    stop = []

    async def host():
        while not stop:
            await p.set(value(w.rng))
            await w.delay(w.rng.choice([0, w.rng.uniform(0, 400_000)]))
    t = w.start(host())
    for _ in range(12):
        await p.exchange(w.rng.choice([20_000, w.rng.uniform(20_000, 100_000)]))
    stop.append(1)
    await t
    await p.exchange()
    await p.verify()


async def hammering(w):
    """the host writes without a pause, many short exchanges: a write may fall on the very moment of the question"""
    p = Partner(w, "fast")
    stop = []

    async def host():
        while not stop:
            await p.set(value(w.rng))
    t = w.start(host())
    for _ in range(40):
        await p.exchange(w.rng.uniform(20_000, 21_000), 10_000, tail=0)
    stop.append(1)
    await t
    await p.exchange(20_000, 10_000)
    await p.verify()


async def several_commands(w):
    p = Partner(w)
    for _ in range(3):
        for _ in range(4):
            t = p.set(value(w.rng))
        await t
        await p.exchange(20_000, 10_000)
    await p.verify()


async def other_address(w):
    p = Partner(w)
    await p.set(value(w.rng))
    for _ in range(5):
        a = w.rng.choice([0x81, 0x80, 0x00, 0x02, 0x03, 0x41, 0x42, 0xFF, 0x01 ^ 1 << w.rng.randrange(8)])
        n = w.rng.randrange(1, 9)
        await p.foreign([a] + ([1, 0x42] if n > 2 and w.rng.random() < .5 else []), n, 20_000, w.rng.random() < .7, w.rng.choice([8, 8, w.rng.randrange(1, 9)]) if n > 1 else 8)
        await p.exchange(20_000)
    await p.verify()


async def memory_card(w):
    p = Partner(w)
    await p.set(value(w.rng))
    await p.foreign([0x81, 0x52], 140)
    await p.exchange(20_000, 10_000)
    await p.verify()


async def unknown_second(w):
    p = Partner(w)
    await p.set(value(w.rng))
    for _ in range(5):
        b = w.rng.choice([0x43, 0x40, 0x01, 0x00, 0xFF, 0x42 ^ 1 << w.rng.randrange(8), 0x21, 0x84, 0x45])
        n = w.rng.randrange(2, 9)
        await p.foreign([1, b], n, 20_000, w.rng.random() < .7, w.rng.choice([8, w.rng.randrange(1, 9)]) if n > 2 else 8)
        await p.exchange(20_000)
    await p.verify()


async def all_bytes(w):
    """every first byte and every second byte, a few per run"""
    p = Partner(w)
    for _ in range(6):
        a = w.rng.randrange(256)
        if a == 1: a = 2
        await p.foreign([a, 0x42], 2, 20_000, False)
        b = w.rng.randrange(256)
        if b == 0x42: b = 2
        await p.foreign([1, b], 3, 20_000, False)
    await p.exchange(20_000)
    await p.verify()


async def other_port(w):
    p = Partner(w)
    await p.set(value(w.rng))
    for _ in range(4):
        for _ in range(w.rng.randrange(1, 3)):
            await p.other_port(w.rng.randrange(1, 6), w.rng.choice([8, w.rng.randrange(1, 9)]))
            await w.delay(10_000)
        await p.exchange(w.rng.choice([20_000, 20_000, 50_000]))
    await p.verify()


async def broken_off(w):
    """ATT rises anywhere; 20 us later a whole exchange"""
    p = Partner(w)
    for _ in range(7):
        await p.set(value(w.rng)) if w.rng.random() < .5 else None
        for _ in range(w.rng.randrange(1, 4)):
            n = w.rng.randrange(5)
            k = w.rng.randrange(4)
            if k == 0:
                s = (n, 0, w.rng.choice([0, w.rng.uniform(0, 30_000)]))                 # between two bytes, after the pulse
            elif k == 1:
                s = (n, w.rng.randrange(1, 8), w.rng.choice([0, w.rng.uniform(0, 9000)]))   # in a byte
            else:
                s = (n + .5, 0, w.rng.choice([0, w.rng.uniform(0, 12_000)]))            # before, during or just after the pulse
            await p.exchange(20_000, stop=s)
        await p.exchange(20_000, 10_000)
    await p.verify()


async def ack_edge(w):
    """ATT rises in fine steps around the pulse"""
    p = Partner(w, "fast")
    for _ in range(12):
        await p.exchange(20_000, 10_000, stop=(w.rng.randrange(4) + .5, 0, w.rng.uniform(3500, 9500)))
    await p.exchange(20_000, 10_000)
    await p.verify()


async def short_select(w):
    """ATT low for a moment without any clock"""
    p = Partner(w)
    for _ in range(8):
        ex = await p.select(20_000, w.rng.choice([w.rng.uniform(50, 3000), w.rng.uniform(1000, 30_000)]))
        await p.deselect(ex)
        if w.rng.random() < .5:
            await p.exchange(20_000, 10_000)
    await p.exchange(20_000, 10_000)
    await p.verify()


async def mixture(w):
    p = Partner(w)
    stop = []

    async def host():
        while not stop:
            await w.delay(w.rng.uniform(0, 1_500_000))
            await p.set(value(w.rng))
    t = w.start(host())
    for _ in range(14):
        k = w.rng.randrange(6)
        if k == 0:
            await p.foreign([w.rng.choice([0x81, 0x21, 0x00])], w.rng.randrange(1, 12), 20_000)
        elif k == 1:
            await p.foreign([1, w.rng.choice([0x43, 0x4D, 0x02])], w.rng.randrange(2, 9), 20_000)
        elif k == 2:
            await p.other_port(w.rng.randrange(1, 6), w.rng.randrange(1, 9))
        elif k == 3:
            await p.exchange(20_000, stop=(w.rng.randrange(5), w.rng.randrange(8), w.rng.uniform(0, 9000)))
        else:
            await p.exchange(20_000, tail=0)
    stop.append(1)
    await t
    await p.exchange(20_000)
    await p.verify()

SCENARIOS = {
    "fast": (simple("fast"), 20_000), "slow": (simple("slow"), 20_000), "mixed": (simple("mixed"), 20_000), "skew": (simple("skew"), 20_000),
    "no command": (no_command, 20_000), "closely": (closely, 20_000), "long pause": (long_pause, 60_000),
    "commands during": (commands_during, 60_000), "hammering": (hammering, 60_000), "several commands": (several_commands, 20_000),
    "other address": (other_address, 40_000), "memory card": (memory_card, 40_000), "unknown second": (unknown_second, 40_000),
    "all bytes": (all_bytes, 40_000), "other port": (other_port, 40_000), "broken off": (broken_off, 60_000),
    "ack edge": (ack_edge, 30_000), "short select": (short_select, 30_000), "mixture": (mixture, 60_000),
}
