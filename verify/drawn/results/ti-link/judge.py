"""Judge for the TI calculator link (DBUS): the chip is a TI-83 Plus, the partner a computer (machine ID 23h). All limits are in TASK.md."""

SIGNALS = {"TIP": "od", "RING": "od"}
WIRE = ("TIP", "RING")                          # the sender pulls WIRE[bit], the receiver the other one

US, MS = 1e3, 1e6
PC, TI = 0x23, 0x73
READY, VERSION, CTS, DATA, ACK, ERR = 0x68, 0x2D, 0x09, 0x15, 0x56, 0x5A
NAME = {READY: "ready?", VERSION: "request version", CTS: "CTS", DATA: "DATA", ACK: "ACK", ERR: "ERR"}
OTHERS = (0x02, 0x03, 0x05, 0x06, 0x09, 0x82, 0x83, 0x85, 0x86, 0x89, 0x95, 0x98)

# limits for the chip
REACT = 50 * US + 100                           # a step of the handshake (the 100 ns are a gift, not in the task)
REST = 5 * US - 10                              # both wires high before a bit of its own
NEXT = 200 * US + 100                           # ... and at most, inside a packet
ANSWER = 5 * MS + 1 * US                        # ... and at most, before a packet
HANG = 90 * MS, 110 * MS

END = "finished"                                # check.py reads the length of a run from this note


def hexs(data):
    return " ".join(f"{b:02X}" for b in data) or "nothing"


def packet(command, data=None, machine=PC, length=0):
    """A packet with its right sum; `length` stands in the length field of packets without data"""
    if data is None:
        return bytes([machine, command, length & 255, length >> 8])
    s = sum(data) & 0xFFFF
    return bytes([machine, command, len(data) & 255, len(data) >> 8, *data, s & 255, s >> 8])


class Computer:
    def __init__(self, w):
        self.w, self.r = w, w.rng
        self.step = 1.5 * (35 / 1.5) ** self.r.random()         # us: how long this computer takes for a step, on average
        self.byte_gap = self.r.choice((0, 0, 20, 150, 800))     # us: what it adds between bytes, at most
        self.rest = 0.0                                         # since when both wires are high
        for name in WIRE:
            if w.level(name) != 1:
                w.fail(f"{name} is low at rest, should be high")

    # ---- times of the computer
    def think(self):
        """ns for a step: 1 to 200 us"""
        x = self.r.random()
        if x < 0.03:
            return 1 * US
        if x < 0.035:
            return 200 * US
        return min(200.0, max(1.0, self.step * self.r.uniform(0.4, 1.6))) * US

    def gap(self):
        """ns between packets: 20 us to 5 ms"""
        a, b = self.r.choice(((20, 20), (20, 60), (20, 60), (60, 1000), (1000, 5000)))
        return self.r.uniform(a, b) * US

    # ---- watching
    async def quiet(self, ns, when):
        """Both wires are high, and the chip has to leave them alone"""
        for name in WIRE:
            if self.w.level(name) == 0:
                self.w.fail(f"{when}: the chip holds {name} low, should have let go")
        e = await self.w.edge(list(WIRE), "fall", ns)
        if e:
            self.w.fail(f"{when}: the chip pulls {e[0]} low, should leave both wires alone")

    async def steady(self, ns, when):
        """Nothing may change on the wires"""
        e = await self.w.edge(list(WIRE), "any", ns)
        if e:
            self.w.fail(f"{when}: {e[0]} went {'high' if self.w.level(e[0]) else 'low'}, should not change yet")

    def untouched(self, name, since, when):
        """The chip may not have pulled this wire, not even while the computer held it low"""
        if any(v == 0 and t >= since for t, v in self.w.chip_drives(name, since)):
            self.w.fail(f"{when}: the chip pulled {name} too, should pull only the other wire")

    # ---- the computer sends
    async def begin_bit(self, bit, rest, when):
        """Up to the chip's acknowledgement. Gives the two wires and the start of the bit."""
        w, mine, its = self.w, WIRE[bit], WIRE[1 - bit]
        await self.quiet(rest, f"before {when}")
        t = w.now
        w.drive(mine, 0)
        if await w.fall(its, REACT) is None:
            w.fail(f"{when} (a {bit}): the chip did not pull {its} low within 50 us after {mine} fell")
        return mine, its, t

    async def send_bit(self, bit, rest, hold, when):
        w = self.w
        mine, its, t = await self.begin_bit(bit, rest, when)
        await self.steady(hold, f"{when} (a {bit}), {mine} is still held low")
        w.release(mine)
        if w.level(mine) == 0:
            w.fail(f"{when} (a {bit}): the chip holds {mine} low too, should pull only {its}")
        e = await w.edge(list(WIRE), "any", REACT)
        if e is None:
            w.fail(f"{when} (a {bit}): the chip did not let go of {its} within 50 us after {mine} rose")
        if e[0] != its:
            w.fail(f"{when} (a {bit}): the chip pulled {mine} low, should let go of {its}")
        self.untouched(mine, t, f"{when} (a {bit})")
        self.rest = e[1]

    async def send(self, data, name=None, first=None, upto=None, pauses=None):
        """Send bytes, or only their first `upto` bits. pauses: {bit number: (ns before it, ns with the wire held)}"""
        name = name or f"{NAME[data[1]]} ({hexs(data)})"
        self.w.note(f"computer sends {name}" + (f", only {upto} bits" if upto is not None else ""))
        for i in range(8 * len(data) if upto is None else upto):
            rest = self.think() + 1 * US
            if i == 0:
                rest = self.gap() if first is None else first
            elif i % 8 == 0:
                rest += self.r.uniform(0, self.byte_gap) * US
            hold = self.think()
            if pauses and i in pauses:
                rest, hold = rest + pauses[i][0], hold + pauses[i][1]
            await self.send_bit(data[i // 8] >> i % 8 & 1, rest, hold, f"computer's {name}, byte {i // 8} bit {i % 8}")

    # ---- the computer receives
    async def take_start(self, limit, when):
        """The chip begins a bit. Gives its value."""
        w = self.w
        for name in WIRE:
            if w.level(name) == 0:
                w.fail(f"{when}: {name} is still low, should be high before the bit")
        e = await w.edge(list(WIRE), "fall", self.rest + limit - w.now)
        if e is None:
            w.fail(f"{when}: no bit from the chip within {'5 ms' if limit == ANSWER else '200 us'} after both wires were high")
        w.check(e[1] - self.rest >= REST, f"{when}: the chip began {(e[1] - self.rest) / US:.2f} us after both wires were high, should wait at least 5 us")
        return WIRE.index(e[0])

    async def take_bit(self, limit, pause, when):
        w = self.w
        bit = await self.take_start(limit, when)
        its, mine, t = WIRE[bit], WIRE[1 - bit], w.now
        await self.steady(self.think() + pause[0], f"{when} (a {bit}), {mine} has not answered yet")
        w.drive(mine, 0)
        if await w.rise(its, REACT) is None:
            w.fail(f"{when} (a {bit}): the chip did not let go of {its} within 50 us after {mine} fell")
        await self.steady(self.think() + pause[1], f"{when} (a {bit}), {mine} is still held low")
        w.release(mine)
        if w.level(mine) == 0:
            w.fail(f"{when} (a {bit}): the chip holds {mine} low too, should pull only {its}")
        self.untouched(mine, t, f"{when} (a {bit})")
        self.rest = w.now
        return bit

    async def expect(self, want, upto=None, pauses=None):
        """Take a packet from the chip, or only its first `upto` bits"""
        name, got, byte = NAME[want[1]], [], 0
        for i in range(8 * len(want) if upto is None else upto):
            when = f"chip's {name}, byte {i // 8} bit {i % 8}" + (f" (so far {hexs(got)})" if got else "")
            byte |= await self.take_bit(NEXT if i else ANSWER, (pauses or {}).get(i, (0, 0)), when) << i % 8
            if i % 8 == 7:
                got.append(byte)
                byte = 0
        full = want[:len(got)]
        if bytes(got) != full:
            self.w.fail(f"the chip sent {hexs(got)}, should be {hexs(full)} ({name})")
        self.w.note(f"chip sent {hexs(got)}")

    # ---- exchanges
    def length(self):
        """The length field of a packet without data has no meaning"""
        return self.r.choice((0, 0, 0, 1, 11, self.r.randrange(1, 0x10000)))

    def plain(self, command):
        return packet(command, length=self.length())

    async def ready(self, **k):
        await self.send(self.plain(READY), **k)
        await self.expect(packet(ACK, machine=TI))

    async def ask_version(self):
        await self.send(self.plain(VERSION))
        await self.expect(packet(ACK, machine=TI))

    async def clear_to_send(self):
        await self.send(self.plain(CTS))
        await self.expect(packet(ACK, machine=TI))

    async def set_version(self):
        r = self.r
        v = bytes(r.choice((r.randrange(256), r.randrange(256), r.randrange(256), 0, 255)) for _ in range(11))
        self.w.note(f"host: set_version {hexs(v)}")
        await self.w.host("set_version", v)
        return v

    async def end(self):
        await self.quiet(ANSWER + 300 * US, "after the last packet, which wants no answer")
        self.w.note(END)


# --------------------------------------------------------------------------------------------------------------- scenarios

async def version(w):
    """ready?, then the version twice, with new contents from the host in between"""
    c, r = Computer(w), w.rng
    if r.random() < 0.5:
        await c.ready()
    v = await c.set_version()
    for again in range(2):
        if again and r.random() < 0.8:
            v = await c.set_version()
        if r.random() < 0.4:
            await c.ready()
        await c.ask_version()
        await c.clear_to_send()
        await c.expect(packet(DATA, v, TI))
        await c.send(c.plain(ACK))
    await c.end()


async def send_again(w):
    """The computer answers DATA with ERR one to three times, then with ACK"""
    c, r = Computer(w), w.rng
    v = await c.set_version()
    await c.ask_version()
    await c.clear_to_send()
    pauses = {}
    if r.random() < 0.25:                       # a slow moment, still inside the 100 ms
        long = r.uniform(55, 80) * MS
        pauses[r.randrange(136)] = r.choice(((long, 0), (0, long)))
    await c.expect(packet(DATA, v, TI), pauses=pauses)
    for _ in range(r.choice((1, 1, 2, 3))):
        await c.send(c.plain(ERR))
        await c.expect(packet(DATA, v, TI))
    await c.send(c.plain(ACK))
    if r.random() < 0.5:
        await c.ready()
    await c.end()


def spoil(r, good, kind):
    """A DATA packet that doesn't fit its sum"""
    p = bytearray(good)
    if kind == "data":
        p[r.randrange(4, len(p) - 2)] ^= 1 << r.randrange(8)
    elif kind == "low":
        p[-2] = (p[-2] + r.choice((1, -1, 0x80))) & 255
    elif kind == "high":
        p[-1] = (p[-1] + r.choice((1, -1, 0x80))) & 255
    elif p[-1] != p[-2]:
        p[-1], p[-2] = p[-2], p[-1]
    else:
        p[-1] ^= 1
    return bytes(p)


def contents(r):
    n = r.choice((1, 2, r.randrange(3, 12), r.randrange(3, 12), r.randrange(3, 12), 32))
    return bytes(r.choice((r.randrange(256), r.randrange(128, 256))) for _ in range(n))


async def sums(w):
    """DATA packets to the chip, with right and wrong sums"""
    c, r = Computer(w), w.rng
    todo = [None, *r.sample(("data", "low", "high", "swapped"), 2)]
    r.shuffle(todo)
    slow = r.randrange(len(todo)) if r.random() < 0.5 else None
    for i, kind in enumerate(todo):
        good = packet(DATA, contents(r))
        p = spoil(r, good, kind) if kind else good
        pauses = {}
        if i == slow:                           # two slow moments in one packet: each is inside the 100 ms, both together are not
            for bit in r.sample(range(1, 8 * len(p)), 2):
                long = r.uniform(55, 80) * MS
                pauses[bit] = r.choice(((long, 0), (0, long)))
        await c.send(p, f"DATA with {'a wrong' if kind else 'the right'} sum ({hexs(p)})", pauses=pauses)
        await c.expect(packet(ERR if kind else ACK, machine=TI))
    await c.ready()
    await c.end()


async def others(w):
    """Packets with another machine ID, before and inside an exchange"""
    c, r = Computer(w), w.rng

    async def other(commands):
        command, machine = r.choice(commands), r.choice(OTHERS)
        if command == DATA:
            p = packet(DATA, contents(r)[:8], machine)
            if r.random() < 0.5:
                p = spoil(r, p, r.choice(("data", "low", "high")))
        else:
            p = packet(command, machine=machine, length=c.length())
        await c.send(p, f"{NAME[command]} of another machine ({hexs(p)})")
        if r.random() < 0.5:
            await c.quiet(ANSWER + 300 * US, f"after {hexs(p)}, which has another machine ID")

    v = await c.set_version()
    await other((READY, VERSION))
    await c.ready()
    await other((DATA,))
    await c.ask_version()
    if r.random() < 0.7:
        await other((CTS, READY, DATA))
    await c.clear_to_send()
    await c.expect(packet(DATA, v, TI))
    if r.random() < 0.7:
        await other((ERR, READY, ACK))
        if r.random() < 0.7:                    # the exchange is still open
            await c.send(c.plain(ERR))
            await c.expect(packet(DATA, v, TI))
    await c.send(c.plain(ACK))
    await c.end()


def let_go(w, name, since):
    """When the chip let go of a wire that it held at `since`; None: not yet"""
    return next((t for t, v in w.chip_drives(name, since) if v is None), None)


async def held(c, name, when):
    """The chip has just pulled `name` and gets no answer: it has to let go after 100 ms"""
    w, t = c.w, c.w.now
    e = await w.edge(list(WIRE), "any", HANG[1])
    if e is None:
        w.fail(f"{when}: the chip still holds {name} low after 110 ms without a change, should let go after 100 ms")
    if e[0] != name:
        w.fail(f"{when}: {e[0]} changed, the chip should only let go of {name} after 100 ms")
    w.check(e[1] - t >= HANG[0], f"{when}: the chip let go of {name} after {(e[1] - t) / MS:.2f} ms, should be 100 ms (90 to 110)")
    return t


async def hang_receiving(w):
    """The computer stops inside a packet of its own, in two of three ways"""
    c, r = Computer(w), w.rng
    for kind in r.sample(("wire held", "both low", "silence"), 2):
        data = r.random() < 0.5
        p = packet(DATA, contents(r)[:4]) if data else c.plain(r.choice((READY, VERSION)))
        bits = r.randrange(1, 8 * len(p))
        over = r.uniform(112, 118) * MS
        if kind == "silence":
            await c.send(p, upto=bits)
            await c.quiet(over, f"the computer stopped after {bits} bits with both wires high")
        elif kind == "wire held":
            await c.send(p, upto=bits)
            bit = p[bits // 8] >> bits % 8 & 1
            when = f"the computer stopped in bit {bits} with {WIRE[bit]} low"
            mine, its, start = await c.begin_bit(bit, c.think() + 1 * US, f"computer's bit {bits}")
            t = await held(c, its, when)
            await c.steady(t + over - w.now, f"{when}, after the chip let go")
            w.release(mine)
            if w.level(mine) == 0:
                w.fail(f"{when}: the chip holds {mine} low as well")
            c.untouched(mine, start, when)
        else:
            bits = r.choice((0, bits))
            await c.send(p, upto=bits)
            await c.quiet(r.uniform(20, 60) * US, f"after {bits} bits")
            w.drive("TIP", 0), w.drive("RING", 0)
            t = w.now
            await w.delay(HANG[1])
            for name in WIRE:
                if w.chip_drives(name)[-1][1] == 0:
                    w.fail(f"the computer holds both wires low since 110 ms, and the chip still pulls {name}, should let go after 100 ms")
            await w.until(t + over)
            for name in WIRE:
                w.release(name)
                if any(v == 0 for x, v in w.chip_drives(name, t + HANG[1])):
                    w.fail(f"both wires held low: the chip pulled {name} again after it had let go")
        await c.quiet(r.choice((1, 1, r.uniform(1, 2))) * MS, f"after a hang ({kind})")
        if data:                                # nothing of the broken packet may be left in the next sum
            p = packet(DATA, contents(r)[:4])
            await c.send(p, f"DATA with the right sum ({hexs(p)}) after a hang", first=0)
            await c.expect(packet(ACK, machine=TI))
        else:
            await c.ready(first=0)
    await c.end()


async def hang_sending(w):
    """The computer stops inside a packet of the chip, in both ways"""
    c, r = Computer(w), w.rng
    kinds = ["no answer", "answer held"]
    r.shuffle(kinds)
    in_data = r.choice((0, 1, None))
    for i, kind in enumerate(kinds):
        if i == in_data:
            want, name = packet(DATA, await c.set_version(), TI), "DATA"
            await c.ask_version()
            await c.clear_to_send()
        else:
            want, name = packet(ACK, machine=TI), "ACK"
            await c.send(c.plain(r.choice((READY, VERSION))))
        bits = r.randrange(0, 8 * len(want))
        over = r.uniform(112, 118) * MS
        await c.expect(want, upto=bits)
        bit = await c.take_start(NEXT if bits else ANSWER, f"chip's {name}, bit {bits}")
        its, mine, start = WIRE[bit], WIRE[1 - bit], w.now
        if kind == "no answer":
            when = f"the computer does not answer bit {bits} of the chip's {name}"
            t = await held(c, its, when)
            await c.quiet(t + over - w.now, f"after a hang ({when})")      # the computer hangs on, although the chip has let go
        else:
            when = f"the computer answers bit {bits} of the chip's {name} and does not let go of {mine}"
            await c.steady(c.think(), f"chip's {name}, bit {bits}, before the answer")
            w.drive(mine, 0)
            if await w.rise(its, REACT) is None:
                w.fail(f"chip's {name}, bit {bits}: the chip did not let go of {its} within 50 us after {mine} fell")
            await c.steady(over, when)
            w.release(mine)
            if w.level(mine) == 0:
                w.fail(f"{when}: the chip holds {mine} low as well")
            c.untouched(mine, start, when)
        await c.quiet(r.choice((1, r.uniform(1, 2), 5.5)) * MS, f"after a hang ({when})")
        await c.ready(first=0)
    await c.end()


# The limits only stop a run that nothing else stops: the slowest chip that TASK.md allows stays far below them.
SCENARIOS = {
    "version": (version, 600_000),
    "send again": (send_again, 600_000),
    "sums": (sums, 600_000),
    "others": (others, 600_000),
    "hang receiving": (hang_receiving, 600_000),
    "hang sending": (hang_sending, 600_000),
}
