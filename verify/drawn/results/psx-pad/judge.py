"""The PlayStation's side of the controller port, and the verdict on a digital pad (TASK.md)."""

SIGNALS = {"ATT": "in", "CLK": "in", "CMD": "in", "DAT": "od", "ACK": "od"}
IDLE = {"ATT": 1, "CLK": 1, "CMD": 1}

US = 1e3
EPS = 1.0                                   # ns, only against rounding
PHASE = (1.8 * US, 2.2 * US)                # CLK low, CLK high
CMD_LATE = (0, 0.5 * US)                    # CMD after the falling edge
DAT_LATE = 1 * US                           # DAT after the falling edge, at most
HOLD = 1 * US                               # the last bit of a byte after its rising edge, at least
ACK_FROM, ACK_TO = 3 * US, 100 * US         # /ACK falls so long after the last rising edge
ACK_LOW = (2 * US, 20 * US)
AFTER_ACK = (2 * US, 60 * US)               # rise of /ACK to the next byte
SELECT = (10 * US, 100 * US)                # fall of /ATT to the first byte
DESELECT = (5 * US, 150 * US)               # the last rising edge to the rise of /ATT
ATT_HIGH = (20 * US, 200 * US)
LET_GO = 10 * US + EPS                      # after this both wires are free
NO_ACK_GAP = (5 * US, 150 * US)             # between bytes that nobody acknowledges


class Port:
    def __init__(self, w):
        self.w, self.selected = w, []       # selected: [[fall, rise]] of /ATT
        self.free = 0.0                     # /ATT may fall from this time on
        self.slow = [self.near(*PHASE), self.near(*PHASE)]

    def near(self, low, high):
        """Within the limits, often right at one of them"""
        r = self.w.rng
        return r.choice([low, high, r.uniform(low, high), r.uniform(low, high), r.uniform(low, low + (high - low) / 5)])

    # what the chip did
    def level_at(self, log, t):
        v = None
        for at, x in log:
            if at > t:
                break
            v = x
        return v

    def quiet(self, name, since, to, why):
        """The chip must not pull this wire low between the two times"""
        if since > to:
            return
        log = self.w.chip_drives(name)
        pulled = since if self.level_at(log, since) == 0 else next((t for t, v in log if since < t <= to and v == 0), None)
        if pulled is not None:
            self.w.check(False, f"{'/ACK' if name == 'ACK' else name} is pulled low {why} (seen at {pulled / US:.2f} us)")

    def check_answer(self, falls, rises, want, what):
        w, log = self.w, self.w.edges("DAT")
        got = sum(self.level_at(log, t) << i for i, t in enumerate(rises))
        mask = (1 << len(rises)) - 1
        if want is not None and got != want & mask:
            part = "" if len(rises) == 8 else f" (only its first {len(rises)} bits were clocked)"
            w.fail(f"{what}: read {got:02X}h, should be {want & mask:02X}h{part}")
        for i, (f, r) in enumerate(zip(falls, rises)):
            a, b = f + DAT_LATE + EPS, (falls[i + 1] if i + 1 < len(falls) else r + HOLD) - EPS
            moved = next((t for t, _ in log if a < t < b), None)
            if moved is not None:
                w.fail(f"{what}, bit {i}: DAT changes {(moved - f) / US:.2f} us after the falling edge of CLK; it may change up to 1 us after it, "
                       + ("and then not before the next falling edge" if i + 1 < len(falls) else "and then not before 1 us after the last rising edge"))
        return got

    # what the PlayStation does
    async def select(self):
        w = self.w
        await w.until(self.free)
        w.drive("ATT", 0)
        self.selected.append([w.now, None])
        await w.delay(self.near(*SELECT))

    def deselect(self):
        w = self.w
        w.drive("ATT", 1)
        self.selected[-1][1] = w.now
        self.free = w.now + self.near(*ATT_HIGH)

    async def byte(self, value, bits=8, other=None):
        """Clock a byte, or the first bits of one. other: what another device answers on DAT. Ends 1 us after the last rising edge."""
        w, falls, rises = self.w, [], []
        late = self.near(*CMD_LATE)
        for i in range(bits):
            if i:
                await w.until(rises[-1] + self.slow[1])
            w.drive("CLK", 0)
            falls.append(w.now)
            if other is not None:
                w.drive("DAT", other >> i & 1)
            await w.delay(late)
            w.drive("CMD", value >> i & 1)
            await w.until(falls[-1] + self.slow[0])
            w.drive("CLK", 1)
            rises.append(w.now)
        await w.delay(HOLD)
        w.drive("CMD", w.rng.randrange(2))
        return falls, rises

    async def ack(self, end, what):
        """Wait for the chip's /ACK after a byte whose last rising edge was at `end`. Gives the time of its end."""
        w = self.w
        t = next((t for t, v in w.chip_drives("ACK", end) if v == 0), None)
        if t is None:
            t = await w.fall("ACK", end + ACK_TO + 20 - w.now)
        if t is None:
            w.fail(f"no /ACK within 100 us after {what}")
        if not ACK_FROM - EPS <= t - end <= ACK_TO + EPS:
            w.fail(f"/ACK falls {(t - end) / US:.2f} us after the last rising edge of {what}; 3 to 100 us are allowed")
        up = next((u for u, v in w.chip_drives("ACK", t) if u > t and v is None), None)
        if up is None:
            up = await w.rise("ACK", t + ACK_LOW[1] + 20 - w.now)
        if up is None or not ACK_LOW[0] - EPS <= up - t <= ACK_LOW[1] + EPS:
            w.fail(f"/ACK after {what} is low for " + ("more than 20" if up is None else f"{(up - t) / US:.2f}") + " us; 2 to 20 us are allowed")
        return up

    async def read(self, want, second=0x42, more=(), last_bits=8, cut=None, during=None):
        """One exchange with the pad. want: the button values that are right now. second: the second byte; if it isn't 42h, `more` bytes follow it, the last one with `last_bits` bits.
        cut: (byte, bits): raise /ATT after so many bits of that byte. during: (byte, function) to call when this byte begins."""
        w = self.w
        await self.select()
        start, acked = self.selected[-1][0], self.selected[-1][0]
        fill = lambda: 0 if w.rng.random() < 0.6 else w.rng.randrange(256)
        send, answer, got = [0x01, second, w.rng.choice([0, 0, 1, fill()]), fill(), fill()], [None, 0x41, 0x5A, None, None], []
        for n in range(5):
            what = f"byte {n + 1} ({send[n]:02X}h from the PlayStation)"
            bits = cut[1] if cut and cut[0] == n else 8
            if during and during[0] == n:
                during[1]()
            if bits:
                falls, rises = await self.byte(send[n], bits)
                if n == 0:
                    self.quiet("DAT", start, w.now, "before the second byte; only the first byte tells whose turn it is")
                else:
                    if n == 1:
                        self.quiet("DAT", start, falls[0] - EPS, "before the second byte")
                    byte = self.check_answer(falls, rises, answer[n], f"answer in byte {n + 1}")
                    got.append(byte)
                self.quiet("ACK", acked, rises[-1], f"before {what} is complete" if n == 0 else f"a second time after byte {n}, or before {what} is complete")
            if cut and cut[0] == n:
                if bits == 8:
                    await w.delay(self.near(0, 30 * US))
                    self.quiet("ACK", rises[-1], min(w.now, rises[-1] + ACK_FROM - EPS), f"less than 3 us after the last rising edge of {what}")
                else:
                    await w.delay(self.near(0, 5 * US))
                    self.quiet("ACK", acked, w.now, f"though {what} is not complete")
                self.deselect()
                return
            if n == 1 and second != 0x42:
                for i, x in enumerate(more):
                    await w.delay(self.near(*NO_ACK_GAP) - HOLD)
                    await self.byte(x, last_bits if i == len(more) - 1 else 8)
                await w.delay(self.near(*DESELECT) - HOLD)
                self.quiet("ACK", rises[-1], w.now, f"after the unknown second byte {second:02X}h")
                self.quiet("DAT", rises[-1] + LET_GO, w.now, f"more than 10 us after the unknown second byte {second:02X}h")
                self.deselect()
                return
            if n < 4:
                acked = await self.ack(rises[-1], what)
                await w.delay(self.near(*AFTER_ACK))
        await w.delay(self.near(*DESELECT) - HOLD)
        self.quiet("ACK", rises[-1], w.now, "after the fifth byte, the last one")
        self.deselect()
        value = got[2] | got[3] << 8
        names = " or ".join(f"{v:04X}h" for v in want)
        w.check(value in want, f"buttons: read {value:04X}h, should be {names}")

    async def foreign(self, send, answered, selected=True, last_bits=8, quick=False):
        """Bytes for somebody else, answered by him or by nobody. The pad keeps still. Not selected: they are for the other port.
        quick: with short pauses"""
        w = self.w
        if selected:
            await self.select()
        for n, x in enumerate(send):
            last = n == len(send) - 1
            await self.byte(x, last_bits if last else 8, w.rng.randrange(256) if answered and n else None)
            if answered and not last:
                await w.delay(self.near(3 * US, (10 if quick else 30) * US) - HOLD)
                w.drive("ACK", 0)
                await w.delay(self.near(2 * US, 8 * US))
                w.drive("ACK", 1)
                await w.delay(self.near(AFTER_ACK[0], 10 * US) if quick else self.near(*AFTER_ACK))
            elif not last:
                await w.delay(self.near(*NO_ACK_GAP) - HOLD)
        await w.delay(self.near(*DESELECT) - HOLD)
        w.drive("DAT", 1)
        if selected:
            start = self.selected[-1][0]
            for name in ("DAT", "ACK"):
                self.quiet(name, start, w.now, f"though the first byte was {send[0]:02X}h and not 01h")
            self.deselect()
        else:
            self.free = w.now + self.near(10 * US, 50 * US)

    async def finish(self):
        """Wait a little, then look at all the time in which the port was not selected"""
        await self.w.delay(self.near(20 * US, 150 * US))
        since = 0.0
        for fall, rise in self.selected + [[self.w.now, None]]:
            for name in ("DAT", "ACK"):
                self.quiet(name, since, fall - EPS, "while /ATT is high" + (" (more than 10 us after its rise)" if since else ""))
            since = (rise or 0) + LET_GO


def value(w, not_this=None):
    while True:
        v = w.rng.randrange(1 << 16)
        if v != not_this and v & 0xFF != v >> 8:
            return v


async def read_buttons(w):
    p = Port(w)
    if w.rng.random() < 0.6:
        await w.delay(w.rng.uniform(0, 50 * US))
        await p.read([0xFFFF])
    v = value(w)
    await w.host("set_buttons", v)
    for _ in range(w.rng.randint(2, 4)):            # the same value, as often as it is asked for
        await p.read([v])
    await p.finish()


async def changing(w):
    p = Port(w)
    v = value(w)
    await w.host("set_buttons", v)
    for _ in range(w.rng.randint(3, 4)):
        new, box = value(w, v), []
        way = w.rng.random()
        if way < 0.55:                              # the host changes the value during an exchange: old or new, but not a mixture
            await p.read([v, new], during=(w.rng.choice([1, 2, 3, 3, 3, 4]), lambda: box.append(w.host("set_buttons", new))))
            await box[0]
        elif way < 0.85:                            # or just when one begins
            await w.until(p.free)
            task = w.host("set_buttons", new)
            await w.delay(w.rng.uniform(0, 40 * US))
            await p.read([new] if task.done else [v, new])
            await task
        else:                                       # or between two exchanges, perhaps twice
            if w.rng.random() < 0.5:
                await w.host("set_buttons", value(w))
            await w.host("set_buttons", new)
        v = new
        await p.read([v])
    await p.finish()


def noise(w, most):
    """Some bytes, often with a whole request for a pad among them"""
    some = [w.rng.randrange(256) for _ in range(w.rng.randint(0, most - 5))]
    if w.rng.random() < 0.7:
        at = w.rng.randint(0, len(some))
        some[at:at] = [0x01, 0x42, 0x00, 0x00, 0x00]
    return some


def part(w):
    """How many bits of the last byte are clocked before /ATT rises"""
    return w.rng.choice([8, 8, w.rng.randint(1, 7)])


async def other_address(w):
    p = Port(w)
    v = value(w)
    await w.host("set_buttons", v)
    for i in range(2):
        if i == 0 and w.rng.random() < 0.3:         # as many bytes as it takes to read a memory card
            send = [0x81, 0x52]
            while len(send) < 140:
                send += noise(w, 10)
            await p.foreign(send[:140], True, last_bits=part(w), quick=True)
        elif w.rng.random() < 0.5:                  # a memory card that is there
            await p.foreign([0x81, w.rng.choice([0x52, 0x53, 0x57])] + noise(w, 10), True, last_bits=part(w))
        else:                                       # somebody who isn't
            first = w.rng.choice([0x81, 0x80, 0x00, 0x02, 0x03, 0x04, 0x21, 0x42, 0x61, 0x01 ^ 1 << w.rng.randrange(8)])
            await p.foreign([first] + ([0x42, 0, 0, 0] if w.rng.random() < 0.4 else noise(w, 10)), False, last_bits=part(w))
        if w.rng.random() < 0.5:
            await p.read([v])
    await p.read([v])
    await p.finish()


async def unknown_command(w):
    p = Port(w)
    v = value(w)
    await w.host("set_buttons", v)
    for _ in range(2):
        second = w.rng.choice([0x43, 0x44, 0x45, 0x4D, 0x00, 0x42 ^ 1 << w.rng.randrange(8), 0x42 ^ 1 << w.rng.randrange(8), w.rng.randrange(0x50, 0x100)])
        more = w.rng.choice([[], [0, 0, 0], [0x42, 0, 0, 0], [0x01, 0x42, 0, 0, 0]])
        await p.read([v], second=second, more=more, last_bits=part(w))
        if w.rng.random() < 0.5:
            await p.read([v])
    await p.read([v])
    await p.finish()


async def other_port(w):
    p = Port(w)
    v = value(w)
    await w.host("set_buttons", v)
    if w.rng.random() < 0.5:
        await p.read([v])
    for _ in range(2):
        await w.until(p.free)
        await p.foreign([w.rng.choice([0x01, 0x01, 0x81]), 0x42, 0, 0, 0][:w.rng.randint(1, 5)], w.rng.random() < 0.6, False, part(w))
        await p.read([v])
    await p.finish()


async def cut_off(w):
    p = Port(w)
    v = value(w)
    await w.host("set_buttons", v)
    for _ in range(3):
        n = w.rng.choice([0, 1, 1, 2, 3, 4])
        await p.read([v], cut=(n, w.rng.randint(1, 7) if w.rng.random() < 0.7 else w.rng.choice([0, 8] if n < 4 else [0])))
        if w.rng.random() < 0.5:
            await p.read([v])
    await p.read([v])
    await p.finish()


SCENARIOS = {
    "read the buttons": (read_buttons, 20_000),
    "buttons that change": (changing, 30_000),
    "other addresses": (other_address, 30_000),
    "unknown commands": (unknown_command, 20_000),
    "traffic on the other port": (other_port, 20_000),
    "exchanges cut off": (cut_off, 20_000),
}
