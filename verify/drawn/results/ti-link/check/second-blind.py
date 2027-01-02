"""A TI-83 Plus on the DBUS link, written from TASK.md and BENCH.md alone."""

WIRES = ("TIP", "RING")
HANG = 100_000_000          # ns without a change on either wire
ME, COMPUTER = 0x73, 0x23
READY, VERSION, CTS, DATA, ACK, ERR = 0x68, 0x2D, 0x09, 0x15, 0x56, 0x5A


class Hang(Exception):
    pass


class Reference:
    def __init__(self, c):
        self.c = c
        self.version = bytes(11)
        self.last = 0.0                 # the last change on either wire
        for name in WIRES:
            c.release(name)

    async def do(self, command, *args):
        if command != "set_version":
            raise ValueError(command)
        self.version = bytes(args[0])

    # wires

    async def watch(self, name):
        while True:
            t = await self.c.edge(name, "any", 1e12)
            if t is not None:
                self.last = max(self.last, t)

    def high(self, name):
        return self.c.level(name) == 1

    def rest(self):
        return self.high("TIP") and self.high("RING")

    async def wait(self, condition, limit=True):
        """Until the condition holds. Hang if neither wire changes for 100 ms."""
        while not condition():
            left = self.last + HANG - self.c.now if limit else 1e12
            if left <= 1:
                raise Hang
            got = await self.c.edge(list(WIRES), "any", left)
            if got is not None:
                self.last = max(self.last, got[1])

    async def think(self, low=2_000, high=20_000):
        await self.c.delay(self.c.rng.uniform(low, high))

    # bits

    async def get_bit(self, first):
        await self.wait(lambda: not self.rest(), limit=not first)
        # Both low at once is no bit: it stays so until the hang is over.
        await self.wait(lambda: self.high("TIP") or self.high("RING"))
        bit = 1 if self.high("TIP") else 0
        theirs, mine = ("RING", "TIP") if bit else ("TIP", "RING")
        await self.think()
        self.c.drive(mine, 0)
        await self.wait(lambda: self.high(theirs))
        await self.think()
        self.c.release(mine)
        await self.wait(self.rest)
        return bit

    async def put_bit(self, bit, gap):
        mine, theirs = ("RING", "TIP") if bit else ("TIP", "RING")
        await self.wait(self.rest)
        await self.think(*gap)
        self.c.drive(mine, 0)
        await self.wait(lambda: not self.high(theirs))
        await self.think()
        self.c.release(mine)
        await self.wait(self.rest)

    # packets

    async def get_byte(self, first=False):
        value = 0
        for i in range(8):
            value |= await self.get_bit(first and i == 0) << i
        return value

    async def get_packet(self):
        """(machine, command, whether the sum is right)"""
        head = [await self.get_byte(first=i == 0) for i in range(4)]
        good = True
        if head[1] == DATA:
            data = [await self.get_byte() for _ in range(head[2] | head[3] << 8)]
            low = await self.get_byte()
            high = await self.get_byte()
            good = sum(data) & 0xFFFF == low | high << 8
        return head[0], head[1], good

    async def put_packet(self, command, data=b""):
        packet = bytes([ME, command, len(data) & 255, len(data) >> 8]) + data
        if data:
            total = sum(data) & 0xFFFF
            packet += bytes([total & 255, total >> 8])
        gap = (20_000, 1_000_000)
        for byte in packet:
            for i in range(8):
                await self.put_bit(byte >> i & 1, gap)
                gap = (6_000, 40_000)

    async def main(self):
        for name in WIRES:
            self.c.start(self.watch(name))
        state = None                    # None, "asked" (ACK sent, CTS awaited), "sent" (DATA sent)
        while True:
            try:
                await self.wait(self.rest, limit=False)
                machine, command, good = await self.get_packet()
                if machine != COMPUTER:
                    continue
                if command == READY:
                    await self.put_packet(ACK)
                elif command == VERSION:
                    await self.put_packet(ACK)
                    state = "asked"
                elif command == CTS and state == "asked":
                    await self.put_packet(ACK)
                    await self.put_packet(DATA, self.version)
                    state = "sent"
                elif command == ERR and state == "sent":
                    await self.put_packet(DATA, self.version)
                elif command == ACK and state == "sent":
                    state = None
                elif command == DATA:
                    await self.put_packet(ACK if good else ERR)
            except Hang:
                for name in WIRES:
                    self.c.release(name)
                state = None
