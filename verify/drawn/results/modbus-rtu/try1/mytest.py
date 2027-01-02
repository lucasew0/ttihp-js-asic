"""My judge for TASK.md: a Modbus RTU controller and the other servers on the wire. Strict: the limits of the page, without the ones "still accepted"."""

SIGNALS = {"BUS": "io"}
BIT = 1e9 / 19200
CHAR = 11 * BIT
GAP_IN, GAP_OUT = 0.86e6, 2.05e6


def crc(data):
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return bytes([c & 255, c >> 8])


assert crc(b"123456789") == b"\x37\x4B" and crc(bytes.fromhex("110300020003")) == bytes.fromhex("A69B")


def whole(data):
    return bytes(data) + crc(data)


class Bus:
    def __init__(self, w, address):
        self.w, self.r, self.address = w, w.rng, address
        self.regs = [0] * 16
        self.free = 0.0                 # earliest start of the next frame
        self.windows = []               # when the chip may drive
        self.seen = 0
        self.tight = None               # pause between frames: None random, else this
        self.rate = None                # None random, else a factor for the bit
        self.gaps = None                # None random, else a function of the place

    async def set(self, n, v):
        await self.w.host("set_register", n, v)
        self.regs[n] = v
        self.free = max(self.free, self.w.now + 0.1e6)

    async def get(self, n):
        v = await self.w.host("get_register", n)
        self.w.check(v == self.regs[n], f"get_register({n}) gave {v}, should be {self.regs[n]:#x}")
        self.free = max(self.free, self.w.now + 0.1e6)

    async def send(self, frame, bad=(), gaps=None):
        """One frame; bad: places with a wrong parity bit. Returns the end of its last stop bit"""
        w, r = self.w, self.r
        bit = BIT * (self.rate or r.choice([0.98, 1.0, 1.02, r.uniform(0.98, 1.02)]))
        style = r.randrange(4)
        pause = self.tight if self.tight is not None else r.choice([0, 0, r.uniform(0, 1e6), r.uniform(0, 6e6)])
        await w.until(max(self.free + pause, w.now))
        t = w.now
        for i, b in enumerate(frame):
            p = (bin(b).count("1") + (i in bad)) & 1
            for k, l in enumerate([0] + [b >> j & 1 for j in range(8)] + [p, 1]):
                await w.until(t + k * bit)
                w.drive("BUS", l)
            t += 11 * bit
            end = t
            if i < len(frame) - 1:
                g = gaps or self.gaps
                t += g(i) if g else [0, GAP_IN, r.uniform(0, GAP_IN), r.choice([0, 0, 0, GAP_IN])][style]
        await w.until(end)
        late = r.choice([0, 0.1e6, r.uniform(0, 0.1e6)])

        async def let_go():
            await w.delay(late)
            w.release("BUS")
        w.start(let_go())
        self.free = end + GAP_OUT
        return end

    async def answer(self, end, want):
        """Hear the answer and measure it"""
        w, got = self.w, []
        start = await w.fall("BUS", 10e6 - (w.now - end) + 1)
        if start is None:
            w.fail(f"no answer within 10 ms, wanted {want.hex(' ')}")
        w.check(start - end >= 3.5 * CHAR, f"answer begins {(start - end) / 1e3:.1f} us after the request")
        w.check(start - end <= 10e6, "answer too late")
        first = start
        while True:
            v = 0
            for k in range(11):
                await w.until(start + (k + 0.5) * BIT)
                v |= w.level("BUS") << k
            for t, _ in w.edges("BUS", start + 1):
                k = round((t - start) / BIT)
                w.check(abs(t - start - k * BIT) <= 0.01 * k * BIT + 500, f"an edge {(t - start) / 1e3:.2f} us after the start bit")
            b = v >> 1 & 255
            w.check(v & 1 == 0 and v >> 10 == 1, "start or stop bit wrong")
            w.check((bin(b).count("1") + (v >> 9 & 1)) % 2 == 0, f"parity of byte {len(got)} wrong")
            got.append(b)
            last = start
            start = await w.fall("BUS", 0.5 * BIT + 1.5 * CHAR * 1.01 + 1000)
            if start is None:
                break
            w.check(start - last >= CHAR * 0.99 - 500, f"stop bit too short: {(start - last) / 1e3:.1f} us")
            w.check(start - last <= CHAR + 1.5 * CHAR * 1.01, "pause inside the answer too long")
            if len(got) > 300:
                w.fail("endless answer")
        w.check(bytes(got) == want, f"answer {bytes(got).hex(' ')}, should be {want.hex(' ')}")
        over = last + CHAR
        self.windows.append((first - 100, over + 0.5e6))
        self.free = max(over + GAP_OUT, w.now)
        self.over = over

    def expect(self, frame, bad):
        """What the page says: the answer or None; changes self.regs"""
        if bad or len(frame) < 4 or crc(frame[:-2]) != frame[-2:] or frame[0] not in (0, self.address):
            return None
        fn, body = frame[1], frame[2:-2]
        mine = frame[0] != 0
        if fn not in (3, 6):
            return whole([frame[0], fn | 0x80, 1]) if mine else None
        assert len(frame) == 8
        n, v = body[0] << 8 | body[1], body[2] << 8 | body[3]
        if fn == 6:
            if n > 15:
                return whole([frame[0], 0x86, 2]) if mine else None
            self.regs[n] = v
            return bytes(frame) if mine else None
        if not mine:
            return None
        if not 1 <= v <= 125:
            return whole([frame[0], 0x83, 3])
        if n + v > 16:
            return whole([frame[0], 0x83, 2])
        return whole([frame[0], 3, 2 * v] + [x for q in self.regs[n:n + v] for x in (q >> 8, q & 255)])

    async def frame(self, frame, bad=(), gaps=None):
        frame = bytes(frame)
        end = await self.send(frame, bad, gaps)
        want = self.expect(frame, bad)
        if want:
            await self.answer(end, want)
        elif not bad and frame[0] == 0 and crc(frame[:-2]) == frame[-2:]:
            self.free = end + 10e6
        self.end = end
        return want

    async def settle(self):
        """Nothing may come any more; then look at everything the chip drove"""
        w = self.w
        await w.until(max(w.now, self.free) + 12e6)
        drives = w.chip_drives("BUS")
        for i, (t, v) in enumerate(drives):
            if v is not None:
                e = drives[i + 1][0] if i + 1 < len(drives) else w.now
                w.check(any(a <= t and e <= b for a, b in self.windows), f"the chip drives {v} from {t / 1e3:.1f} to {e / 1e3:.1f} us, outside an answer")

    async def registers(self):
        """The host looks at all registers"""
        await self.w.until(max(self.w.now, self.free + 8e6))
        for n in range(16):
            await self.get(n)


async def begin(w, fill=True):
    bus = Bus(w, w.rng.choice([1, 2, 3, 6, 0x11, 0x7F, 0x80, 0xFE - 7, w.rng.randrange(1, 248)]))
    await w.host("set_address", bus.address)
    if fill:
        for n in range(16):
            await bus.set(n, w.rng.choice([0, 0xFFFF, 0xFF, 0xFF00, w.rng.randrange(65536), w.rng.randrange(65536)]))
    bus.free = w.now + GAP_OUT
    return bus


def read(a, n, c):
    return whole([a, 3, n >> 8, n & 255, c >> 8, c & 255])


def write(a, n, v):
    return whole([a, 6, n >> 8, n & 255, v >> 8, v & 255])


def good(bus):
    """A right request to the chip"""
    r, a = bus.r, bus.address
    if r.random() < 0.5:
        n = r.randrange(16)
        return read(a, n, r.randint(1, 16 - n))
    return write(a, r.randrange(16), r.choice([0, 0xFFFF, r.randrange(65536)]))


def refused(bus):
    r, a = bus.r, bus.address
    big = lambda: r.choice([16, 17, 255, 256, 0x100 + r.randrange(16), 0x8000 + r.randrange(16), 0xFFFF, r.randrange(16, 65536)])
    k = r.randrange(7)
    if k == 0:
        return read(a, r.choice([r.randrange(16), big()]), r.choice([0, 126, 127, 128, 256, 257, 0x0101, 0x8001, 0xFFFF, r.randrange(126, 65536)]))
    if k == 1:
        n = r.randrange(16)
        return read(a, n, r.choice([17 - n, 16, 17, 125, 124]) if n else r.choice([17, 125, r.randint(17, 125)]))
    if k == 2:
        return read(a, big(), r.choice([1, 2, 125, r.randint(1, 125)]))
    if k == 3:
        return write(a, big(), r.randrange(65536))
    fn = r.choice([1, 2, 4, 5, 7, 16, 0x43, 0x46, 126, 127, r.randint(7, 127)])
    return whole([a, fn] + [r.randrange(256) for _ in range(r.choice([0, 1, 2, 4, 4, 5, 60, r.randint(0, 60)]))])


def other(bus):
    """A frame between others"""
    r = bus.r
    a = r.choice([x for x in (bus.address ^ 1, bus.address ^ 0x80, (bus.address + 1) & 255, r.randrange(1, 256)) if x not in (0, bus.address)] or [200 if bus.address != 200 else 201])
    k = r.randrange(5)
    if k == 0:
        return write(a, r.randrange(16), r.randrange(65536))
    if k == 1:
        return read(a, r.randrange(16), r.randint(1, 3))
    if k == 2:
        n = r.randint(1, 29)
        return whole([a, 3, 2 * n] + [r.randrange(256) for _ in range(2 * n)])
    if k == 3:                                          # holds a request to the chip
        q = good(bus)
        return whole(bytes([a, 16]) + bytes(r.randrange(256) for _ in range(r.randint(0, 40))) + q + bytes(r.randrange(256) for _ in range(r.randint(0, 10))))
    return whole([a, r.randint(1, 127)] + [r.randrange(256) for _ in range(r.randint(0, 60))])


def damaged(bus):
    """(frame, places of wrong parity): looks like something for the chip, but is not right"""
    r = bus.r
    q = bytearray(r.choice([good, good, refused])(bus))
    if r.random() < 0.3:
        q = bytearray(write(0, r.randrange(16), r.randrange(65536)))
    k = r.randrange(6)
    bad = ()
    if k == 0:                                          # a wrong parity bit, the CRC right
        bad = tuple(r.sample(range(len(q)), r.choice([1, 1, 2])))
    elif k == 1:                                        # a flipped bit, parity as it was
        i = r.randrange(len(q))
        q[i] ^= 1 << r.randrange(8)
        bad = (i,)
    elif k == 2:                                        # two flipped bits: the parity is right
        a, b = r.sample(range(8), 2)
        q[r.randrange(len(q))] ^= 1 << a | 1 << b
    elif k == 3:
        q = q[:r.randint(3, len(q) - 1)] if len(q) > 3 else q
        if len(q) == 4 and crc(q[:-2]) == q[-2:]:
            q[3] ^= 1
    elif k == 4:
        q = (q + bytes([r.choice([0, 255, r.randrange(256)])]))[-64:]
    else:
        q[-1], q[-2] = q[-2], q[-1]
    if not bad and crc(q[:-2]) == bytes(q[-2:]):
        q[-1] ^= 3
    if len(q) < 3:
        q += b"\0"
    return bytes(q), bad


async def any_frame(bus):
    k = bus.r.randrange(10)
    if k < 4:
        await bus.frame(good(bus))
    elif k < 6:
        await bus.frame(refused(bus))
    elif k < 8:
        await bus.frame(other(bus))
    elif k < 9:
        q, bad = damaged(bus)
        await bus.frame(q, bad)
    else:
        await broadcast(bus)


async def broadcast(bus):
    r = bus.r
    k = r.randrange(5)
    if k < 3:
        q = write(0, r.randrange(16), r.randrange(65536))
    elif k == 3:
        q = r.choice([write(0, r.choice([16, 0x100, 0x8001, 0xFFFF]), 1), read(0, 0, r.choice([0, 1, 17]))])
    else:
        q = whole([0, r.choice([1, 4, 5, 16, 70])] + [r.randrange(256) for _ in range(r.randint(0, 8))])
    await bus.frame(q)


async def mixed(w):
    bus = await begin(w)
    for _ in range(12):
        await any_frame(bus)
    await bus.registers()
    await any_frame(bus)
    await bus.settle()


async def tightest(w):
    """All pauses between frames as short as they may be, and the clock at one of its ends"""
    bus = await begin(w)
    bus.tight = 0
    bus.rate = w.rng.choice([0.98, 1.02, None])
    g = w.rng.choice([0, GAP_IN])
    bus.gaps = w.rng.choice([None, lambda i: g])
    for _ in range(14):
        await any_frame(bus)
    await bus.registers()
    await bus.settle()


async def fresh(w):
    """All zeros after the start, the first frame as early as may be"""
    bus = await begin(w, fill=False)
    bus.tight = 0
    await bus.frame(read(bus.address, 0, 16))
    await bus.frame(write(bus.address, 15, 0xA55A))
    await bus.frame(read(bus.address, 0, 16))
    await bus.registers()
    await bus.settle()


async def embedded(w):
    """A request to the chip inside a frame between others, with the longest pauses around it; then a real one at once"""
    bus = await begin(w)
    bus.tight = 0
    for _ in range(4):
        r = w.rng
        q = good(bus) if r.random() < 0.7 else write(0, r.randrange(16), r.randrange(65536))
        a = bus.address ^ 1 or 2
        head = bytes([a, 3]) + bytes(r.randrange(256) for _ in range(r.randint(0, 50)))
        tail = b"" if r.random() < 0.3 else whole(head + q)[-2:]
        f = head + q + tail
        places = {len(head) - 1, len(head) + len(q) - 1}
        await bus.frame(f, gaps=lambda i: GAP_IN if i in places else 0)
        await bus.frame(good(bus))
    await bus.registers()
    await bus.settle()


async def bad_then_good(w):
    bus = await begin(w)
    bus.tight = w.rng.choice([0, None])
    for _ in range(7):
        q, bad = damaged(bus)
        await bus.frame(q, bad)
        if w.rng.random() < 0.5:
            await bus.frame(good(bus))
    await bus.registers()
    await bus.settle()


async def every_parity(w):
    """Wrong parity at each place in turn, and the longest high there can be inside a frame: FF with parity 1 and a full pause"""
    bus = await begin(w)
    bus.tight = 0
    bus.rate = 1.02
    for i in range(8):
        await bus.frame(write(bus.address, w.rng.randrange(16), 0xFFFF), bad=(i,), gaps=lambda i: GAP_IN)
    await bus.frame(write(bus.address, 3, 0xFFFF), gaps=lambda i: GAP_IN)
    bus.rate = 0.98
    await bus.frame(write(bus.address, 3, 0xFFFE), gaps=lambda i: GAP_IN)
    await bus.registers()
    await bus.settle()


async def lengths(w):
    """Frames from 3 to 64 bytes to the chip with functions it doesn't know, and long ones between others"""
    bus = await begin(w)
    bus.tight = 0
    r = w.rng
    for n in [0, 60, r.randint(1, 59)]:
        await bus.frame(whole([bus.address, r.choice([1, 4, 16, 127])] + [r.randrange(256) for _ in range(n)]))
        await bus.frame(whole([bus.address ^ 2 or 9, 3] + [r.randrange(256) for _ in range(n)]))
        await bus.frame(bytes([bus.address, 3, r.randrange(256)]), bad=(2,))
        await bus.frame(good(bus))
    await bus.settle()


async def host_between(w):
    """The host's commands as soon as they may come, and a frame 0.1 ms after them"""
    bus = await begin(w)
    bus.tight = 0
    for _ in range(6):
        k = w.rng.randrange(3)
        if k == 0:
            await bus.frame(good(bus))
            await w.until(bus.over + 1e6)
        elif k == 1:
            q, bad = damaged(bus)
            await bus.frame(q, bad)
            await w.until(bus.end + 10e6)
        else:
            await broadcast(bus)
            await w.until(bus.end + 10e6)
        for _ in range(w.rng.randint(1, 4)):
            n = w.rng.randrange(16)
            if w.rng.random() < 0.5:
                await bus.set(n, w.rng.randrange(65536))
            await bus.get(n)
    await bus.frame(read(bus.address, 0, 16))
    await bus.registers()
    await bus.settle()


async def refusals(w):
    bus = await begin(w)
    for _ in range(10):
        await bus.frame(refused(bus))
    await bus.registers()
    await bus.settle()


SCENARIOS = {f.__name__.replace("_", " "): (f, us) for f, us in [
    (mixed, 1_500_000), (tightest, 1_500_000), (fresh, 300_000), (embedded, 900_000), (bad_then_good, 900_000), (every_parity, 400_000),
    (lengths, 900_000), (host_between, 600_000), (refusals, 900_000)]}
