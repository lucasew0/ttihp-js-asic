"""Judge for a Modbus RTU server (role "device"). The partner plays the controller and the other servers on the same bus."""

SIGNALS = {"BUS": "io"}

BIT = 1e9 / 19200                   # nominal, ns
CHAR = 11 * BIT
ANSWER_MIN = 1_970_000              # from the end of a request's last stop bit to the answer's first start bit
ANSWER_MAX = 10_000_000
GAP_MIN, GAP_MAX = 2_060_000, 4_000_000     # the partner's silence between frames (the task promises at least 2.05 ms)
PAUSE_MAX = 840_000                 # the partner's silence inside a frame (the task allows 0.86 ms)
CHIP_PAUSE = 16.5 * BIT             # the chip's: 1.5 characters
LET_GO = 500_000                    # after the end of its last stop bit the chip may hold the wire so long
SLACK = 500                         # ns, for each edge, besides 1 %
LONGEST = 64                        # bytes of an answer at which the judge stops listening


def crc(data):
    r = 0xFFFF
    for b in data:
        r ^= b
        for _ in range(8):
            r = r >> 1 ^ 0xA001 if r & 1 else r >> 1
    return bytes([r & 0xFF, r >> 8])


def closed(data):
    return bytes(data) + crc(data)


def good(frame):
    return len(frame) >= 4 and crc(frame[:-2]) == frame[-2:]


def be(*words):
    return b"".join(w.to_bytes(2, "big") for w in words)


def hx(data):
    return bytes(data).hex(" ") or "nothing"


class Bus:
    """The controller's view of the bus, and the watch over the chip's side of it"""

    def __init__(self, w, own):
        self.w, self.own = w, own
        self.free_from = 0.0                        # from here on the chip must not drive, until an answer is due
        self.end = 0.0                              # when the last frame on the bus ended
        self.bits = {}                              # each station has a clock of its own

    def near(self, lo, hi):
        """A number between two limits, often at one of them"""
        r = self.w.rng
        return r.choice([lo, hi, r.uniform(lo, hi), r.uniform(lo, hi)])

    def bit_of(self, station):
        if station not in self.bits:
            self.bits[station] = BIT * self.near(0.98, 1.02)
        return self.bits[station]

    def quiet(self, until, why):
        """The chip has had its hands off the wire from free_from until now"""
        held = None
        for t, v in self.w.chip_drives("BUS"):
            if t <= self.free_from:
                held = (self.free_from, v)
                continue
            if held and held[1] is not None:
                break
            if t >= until:
                break
            held = (t, v)
        if held and held[1] is not None and held[0] < until:
            self.w.fail(f"the chip drives BUS to {held[1]} at {held[0] / 1e3:.1f} us, {(held[0] - self.end) / 1e3:.1f} us after the end of the last frame: {why}")

    async def gap(self, lo=GAP_MIN, hi=GAP_MAX):
        await self.w.until(self.end + self.near(lo, hi))

    def pauses(self, n):
        """Silences before the characters 1 to n - 1 of a frame"""
        r = self.w.rng
        style = r.choice(["none", "none", "small", "few"])
        out = [0.0] * n
        if style == "small":
            out = [r.uniform(0, 30_000) for _ in range(n)]
        elif style == "few":
            for _ in range(2):
                out[r.randrange(1, n)] = self.near(1.0 * CHAR, PAUSE_MAX)
        return out

    async def send(self, frame, station=0, bad_parity=None, pauses=None):
        """One frame from the controller (station 0) or from another server"""
        w, bit = self.w, self.bit_of(station)
        pauses = pauses or self.pauses(len(frame))
        self.quiet(w.now, "it has nothing to send now")
        t = w.now
        for i, b in enumerate(frame):
            if i:
                t += pauses[i]
            parity = bin(b).count("1") & 1 ^ (i == bad_parity)
            for k, v in enumerate([0] + [b >> j & 1 for j in range(8)] + [parity, 1]):
                await w.until(t + k * bit)
                w.drive("BUS", v)
            t += 11 * bit
        await w.until(t)
        self.quiet(t, "somebody else is sending")
        self.free_from = self.end = t
        await w.delay(w.rng.uniform(0, 100_000))
        w.release("BUS")
        w.note(f"{'controller' if not station else f'server {station}'} sent {hx(frame)}" + (f", parity of byte {bad_parity} wrong" if bad_parity is not None else ""))

    async def silence(self, why, ns=ANSWER_MAX + 50_000):
        """Nothing may come from the chip"""
        w = self.w
        stop = self.end + ns
        t = await w.fall("BUS", stop - w.now)           # once: a remainder too small for the clock to move must not loop
        if t is not None:
            w.fail(f"the chip pulls BUS low {(t - self.end) / 1e6:.3f} ms after the end of the frame; it must stay silent: {why}")
        self.quiet(w.now, "it must stay silent: " + why)

    async def receive(self, what):
        """One answer of the chip, with its timing"""
        w, asked = self.w, self.end
        if w.level("BUS") == 0:
            w.fail("BUS is low right after the end of the request")
        t = await w.fall("BUS", asked + ANSWER_MAX + 2_000 - w.now)
        if t is None:
            w.fail(f"no answer within {ANSWER_MAX / 1e6:g} ms after {what}")
        if t - asked < ANSWER_MIN:
            w.fail(f"the answer to {what} begins {(t - asked) / 1e6:.3f} ms after the end of the request, sooner than 3.5 characters (2.005 ms; {ANSWER_MIN / 1e6:g} ms at the very least)")
        self.quiet(asked + ANSWER_MIN, "sooner than 3.5 characters after the request")
        got = bytearray()
        while True:
            n = len(got)
            await w.until(t + 10.5 * BIT)
            edges = [(e, v) for e, v in w.edges("BUS", t) if e > t]
            for e, v in edges:
                k = round((e - t) / BIT)
                off = e - t - k * BIT
                if abs(off) > 0.01 * k * BIT + SLACK:
                    w.fail(f"byte {n} of the answer: BUS {'rises' if v else 'falls'} {(e - t) / 1e3:.2f} us after the start bit began, should be {k * BIT / 1e3:.2f} us (bit {k}) within 1 % and 0.5 us")
            level = [[v for e, v in [(t, 0)] + edges if e <= t + (k + 0.5) * BIT][-1] for k in range(11)]
            if level[0]:
                w.fail(f"byte {n} of the answer: the start bit is too short")
            b = sum(v << i for i, v in enumerate(level[1:9]))
            if not level[10]:
                w.fail(f"byte {n} of the answer ({b:#04x} up to there): BUS is low in the stop bit, should be high")
            if level[9] != bin(b).count("1") & 1:
                w.fail(f"byte {n} of the answer, {b:#04x}: the parity bit is {level[9]}, should be {bin(b).count('1') & 1} (even parity)")
            got.append(b)
            if len(got) > LONGEST:
                w.fail(f"the answer to {what} does not end: {len(got)} bytes so far, {hx(got)}")
            new = await w.fall("BUS", t + 11 * BIT * 1.01 + CHIP_PAUSE * 1.01 + SLACK - w.now)
            if new is None:
                break
            if new - t < 11 * BIT * 0.99 - SLACK:
                w.fail(f"byte {n + 1} of the answer begins {(new - t) / 1e3:.2f} us after byte {n}, should be 11 bits, {11 * BIT / 1e3:.2f} us, at least")
            t = new
        self.end = t + 11 * BIT
        self.free_from = self.end + LET_GO + 0.01 * 11 * BIT + SLACK        # its last character may be 1 % longer than the nominal one
        w.note(f"chip answered {hx(got)}")
        self.quiet(w.now, f"{LET_GO / 1e6:g} ms after the last stop bit of its answer (here {len(got)} bytes, up to a silence of more than 1.5 characters) it must have let go")
        return bytes(got)

    async def ask(self, body, answer, what, pauses=None):
        """A request to the chip, and the answer that is due (both without CRC)"""
        w = self.w
        await self.send(closed(bytes([self.own]) + body), pauses=pauses)
        got = await self.receive(what)
        want = closed(bytes([self.own]) + answer)
        if got != want:
            why = ""
            if len(got) < len(want) and want.startswith(got):
                why = f" (the answer stopped, or paused for more than 1.5 characters, after {len(got)} bytes)"
            elif got[:-2] == want[:-2] and len(got) == len(want):
                why = " (only the CRC is wrong)"
            w.fail(f"answer to {what}: expected {hx(want)}, got {hx(got)}{why}")

    async def read(self, regs, start, count):
        await self.ask(b"\x03" + be(start, count), bytes([3, 2 * count]) + be(*regs[start:start + count]), f"read {count} from register {start}")

    async def write(self, regs, n, value):
        body = b"\x06" + be(n, value)
        await self.ask(body, body, f"write {value:#06x} to register {n}")
        regs[n] = value

    async def host_check(self, regs, which):
        """The host looks at registers"""
        w = self.w
        await w.until(self.end + 1_000_000)
        for n in which:
            got = await w.host("get_register", n)
            if type(got) is not int or got != regs[n]:
                w.fail(f"get_register({n}) gives {got if type(got) is not int else hex(got)}, should be {regs[n]:#06x}")
        await self.after_host()

    async def host_set(self, regs, n, value):
        await self.w.until(self.end + 1_000_000)
        await self.w.host("set_register", n, value)
        regs[n] = value
        await self.after_host()

    async def after_host(self):
        w = self.w
        await w.until(max(w.now + 100_000, self.end + self.near(GAP_MIN, GAP_MAX)))

    def other(self):
        """An address that is neither the chip's nor the broadcast's, often one bit away from the chip's"""
        r = self.w.rng
        while True:
            a = r.choice([self.own ^ 1 << r.randrange(8), r.randrange(1, 248)])
            if a != self.own and 1 <= a <= 247:
                return a


def value(r, old=None):
    """A register's contents: two different bytes, and not what was there"""
    while True:
        v = r.choice([r.randrange(1 << 16)] * 7 + [r.choice([0x0001, 0x8000, 0xFF00, 0x00FF, 0xFFFE, 0x7FFF])])
        if v != old and v >> 8 != v & 0xFF:
            return v


async def setup(w, fill):
    """Address and some registers by the host; the others keep their 0"""
    r = w.rng
    own = r.choice([1, 247, r.randrange(1, 248), r.randrange(1, 248), r.randrange(1, 248)])
    bus, regs = Bus(w, own), [0] * 16
    bus.quiet(w.now, "at rest nobody drives it")
    if w.level("BUS") != 1:
        w.fail("BUS is low at rest, should be high")
    await w.host("set_address", own)
    for n in r.sample(range(16), fill):
        regs[n] = value(r)
        await w.host("set_register", n, regs[n])
    bus.quiet(w.now, "at rest nobody drives it")
    bus.end = w.now
    w.note(f"own address {own}, registers {' '.join(f'{v:04x}' for v in regs)}")
    await bus.gap()
    return bus, regs


async def finish(bus):
    """The chip has let go of the wire and keeps off it"""
    await bus.silence("the exchange is over", bus.w.now - bus.end + 1_500_000)


async def read_registers(w):
    r = w.rng
    bus, regs = await setup(w, r.randrange(8, 15))
    n = r.randrange(1, 6)
    await bus.read(regs, 16 - n, n)                         # up to the very last register
    await bus.gap(GAP_MIN, GAP_MIN)
    n = r.choice([16, 16, r.randrange(5, 12)])
    start = r.randrange(0, 17 - n)
    await bus.read(regs, start, n)
    n = r.randrange(16)
    await bus.host_set(regs, n, value(r, regs[n]))          # the new value, not the old one
    await bus.read(regs, n, 1)
    await finish(bus)


async def write_registers(w):
    r = w.rng
    bus, regs = await setup(w, 5)
    a, b = r.choice([(0, 15), (15, 0), tuple(r.sample(range(16), 2))])
    await bus.write(regs, a, value(r, regs[a]))
    await bus.gap(GAP_MIN, GAP_MIN)
    await bus.write(regs, b, value(r, regs[b]))
    await bus.gap()
    await bus.write(regs, a, value(r, regs[a]))             # once more: the last one counts
    await bus.host_check(regs, [a, b, r.randrange(16)])
    start = min(a, 15 - r.randrange(3))
    await bus.read(regs, start, min(3, 16 - start))
    await finish(bus)


async def exceptions(w):
    r = w.rng
    bus, regs = await setup(w, 6)
    n = r.randrange(16)
    todo = []
    # 01: another function; some of them would change register n
    fn = r.choice([1, 2, 4, 5, 7, 16, 16, 22, 0x43, 0x46, 0x13, 0x23, 0x7F, r.randrange(8, 128)])
    if fn == 16:
        k = r.randrange(1, 17 - n)
        rest = be(n, k) + bytes([2 * k]) + be(*[value(r) for _ in range(k)])
    elif fn in (1, 2, 4, 5, 0x43, 0x46, 0x13, 0x23):
        rest = be(n, r.choice([1, 2, 0xFF00]))
    elif fn == 22:
        rest = be(n, value(r), value(r))
    else:
        rest = bytes(r.randrange(256) for _ in range(r.randrange(0, 9)))
    todo.append((bytes([fn]) + rest, 1, f"function {fn}"))
    # 02: a read that goes a little beyond register 15, and one that is far off or whose end is at 65536 or more
    k = r.randrange(1, 16)
    for start, count in (r.choice([(16, 1), (n, 17 - n), (n, 17 - n), (0, 17), (0, 125)]),
                         r.choice([(0x100 + n, 1), (0x8000 + n, 1), (0xFFFF, 2), (65536 - k, k + 1), (65536 - k, k), (r.randrange(17, 65000), r.randrange(1, 17))])):
        todo.append((b"\x03" + be(start, count), 2, f"read {count} from register {start}"))
    # 02: a write beyond register 15
    far = r.choice([16, 16 + n, 0x100 + n, 0x8000 + n, 0x1000 + n])
    todo.append((b"\x06" + be(far, value(r, regs[n])), 2, f"write to register {far}"))
    # 03: a wrong count, with a right or a wrong register
    start, count = r.choice([0, n, 16, 0x300]), r.choice([0, 0, 126, 128, 0x100, 0x101, 0x8001, r.randrange(126, 65536)])
    todo.append((b"\x03" + be(start, count), 3, f"read {count} from register {start}"))
    r.shuffle(todo)
    for body, code, what in todo:
        await bus.ask(body, bytes([body[0] | 0x80, code]), what)
        await bus.gap()
    start = min(n, 14)
    await bus.read(regs, start, 2)                          # nothing has changed, and the chip still answers
    await bus.host_check(regs, [n])
    await finish(bus)


async def damaged_frames(w):
    r = w.rng
    bus, regs = await setup(w, 4)
    which = r.sample(range(16), 3)
    kinds = ["crc", "parity", "length"]
    r.shuffle(kinds)
    # the CRC counts for a read and for a broadcast as well
    n = which[0]
    frame = closed(r.choice([bytes([bus.own, 3]) + be(n, 1), b"\0\x06" + be(n, value(r, regs[n]))]))
    i = r.choice([6, 7])
    await bus.send(frame[:i] + bytes([frame[i] ^ 1 << r.randrange(8)]) + frame[i + 1:])
    await bus.silence("the CRC was wrong")
    for n, kind in zip(which, kinds):
        frame = closed(bytes([bus.own, 6]) + be(n, value(r, regs[n])))
        bad_parity = None
        if kind == "parity":
            bad_parity, why = r.randrange(8), "a character had a wrong parity bit"
        else:
            whole = frame
            while good(frame):
                frame, why = whole, "the CRC was wrong"
                if kind == "length":
                    if r.random() < 0.5:
                        frame, why = whole[:-r.randrange(1, 6)], "the frame was cut short, its CRC is not right"
                    else:
                        frame, why = whole + bytes([r.randrange(1, 256)]), "the frame had a byte too many, its CRC is not right"
                else:
                    how = r.randrange(4)
                    if how == 0:
                        frame = whole[:-2] + whole[:-3:-1]                           # high byte first
                    else:
                        i, flip = (r.randrange(1, 6), 6, 7)[how - 1], 1 << r.randrange(8)
                        frame = whole[:i] + bytes([whole[i] ^ flip]) + whole[i + 1:]
        await bus.send(frame, bad_parity=bad_parity)
        if r.random() < 0.5:
            await bus.silence(why)
        else:
            await bus.gap(GAP_MIN, GAP_MIN + 200_000)       # the controller goes on at once
    n = which[0]
    await bus.read(regs, n, 1)
    await bus.host_check(regs, which)
    await finish(bus)


async def neighbours(w):
    r = w.rng
    bus, regs = await setup(w, 5)
    n, m = r.sample(range(16), 2)
    other = bus.other()
    kinds = ["write", "read"]
    r.shuffle(kinds)
    for kind in kinds:
        if kind == "write":
            frame = closed(bytes([other, 6]) + be(n, value(r, regs[n])))
            await bus.send(frame)
            if r.random() < 0.4:                            # that server is not there
                await bus.silence(f"the request was for server {other}, not for {bus.own}")
                continue
            await bus.gap()
            await bus.send(frame, other)
        else:
            # another server's answer, with something in it that looks like a request to the chip
            inner = closed(bytes([bus.own, 6]) + be(m, value(r, regs[m])))
            before = bytes(r.randrange(256) for _ in range(r.choice([1, 3, 5] + 3 * [r.randrange(25, 48, 2)])))       # the whole frame: up to 63 bytes
            after = bytes(r.randrange(256) for _ in range(r.choice([1, 3])))
            data = before + inner + after
            await bus.send(closed(bytes([other, 3]) + be(r.randrange(200), len(data) // 2)))
            await bus.gap()
            frame = closed(bytes([other, 3, len(data)]) + data)
            pauses = [0.0] * len(frame)
            pauses[3 + len(before)] = pauses[3 + len(before) + 8] = bus.near(CHAR, PAUSE_MAX)
            await bus.send(frame, other, pauses=pauses)
        await bus.gap(GAP_MIN, GAP_MIN + 200_000)
    await bus.read(regs, n, 1)
    await bus.host_check(regs, [n, m])
    await finish(bus)


async def broadcast(w):
    r = w.rng
    bus, regs = await setup(w, 5)
    n, m = r.sample(range(16), 2)
    todo = ["write", "other"]
    r.shuffle(todo)
    for kind in todo:
        if kind == "write":
            v = value(r, regs[n])
            await bus.send(closed(b"\0\x06" + be(n, v)))
            regs[n] = v
        else:
            body = r.choice([b"\x03" + be(m, 1), b"\x06" + be(r.choice([16, 0x100]) + m, value(r, regs[m])), b"\x03" + be(0, 0),
                             b"\x10" + be(m, 1) + b"\x02" + be(value(r, regs[m]))])
            await bus.send(closed(b"\0" + body))
        await bus.silence("a broadcast gets no answer")
    if r.random() < 0.5:
        await bus.host_check(regs, [n, m])
    await bus.read(regs, n, 1)
    await bus.host_check(regs, [n, m])
    await finish(bus)


SCENARIOS = {"read registers": (read_registers, 300_000),
             "write registers": (write_registers, 300_000),
             "exceptions": (exceptions, 300_000),
             "damaged frames": (damaged_frames, 300_000),
             "neighbours": (neighbours, 300_000),
             "broadcast": (broadcast, 300_000)}
