"""WRONG: After giving up in a packet of its own, sends it again.
Otherwise a copy of reference.py."""

WIRE = ("TIP", "RING")                          # the sender pulls WIRE[bit], the receiver the other one
US, MS = 1e3, 1e6
PC, TI = 0x23, 0x73
READY, VERSION, CTS, DATA, ACK, ERR = 0x68, 0x2D, 0x09, 0x15, 0x56, 0x5A


class Hang(Exception):
    pass


class Reference:
    # ns: the least and the most that this device takes (the task allows more)
    REACT = 0.2 * US, 12 * US                   # a step of the handshake
    REST = 6 * US, 20 * US                      # both wires high before a bit of its own
    ANSWER = 30 * US, 900 * US                  # ... and before a packet
    HANG = 100 * MS

    def __init__(self, c):
        self.c = c
        self.version = bytes(11)                # contents of the DATA packet, from the host
        self.asked = False                      # a version was requested, CTS may come
        self.last = 0.0                         # the last change of a wire
        for name in WIRE:
            c.release(name)

    async def do(self, command, *args):
        if command == "set_version":
            self.version = bytes(args[0])

    async def main(self):
        while True:
            try:
                await self.handle(await self.receive())
            except Hang:
                again = self.sending
                for name in WIRE:
                    self.c.release(name)
                self.asked = False
                for name in ("TIP", "RING", "TIP"):
                    await self.c.wait_level(name, 1)
                if again:
                    try:
                        await self.send(*again)
                    except Hang:
                        pass

    # ---- bits
    async def wait(self, name, level):
        """Until a wire has this level; Hang after 100 ms without a change"""
        if await self.c.wait_level(name, level, self.last + self.HANG - self.c.now) is None:
            raise Hang
        self.last = self.c.now

    async def react(self):
        await self.c.delay(self.c.rng.uniform(*self.REACT))

    async def take_bit(self, first):
        c = self.c
        if c.level("TIP") and c.level("RING"):
            if await c.edge(WIRE, "fall", None if first else self.last + self.HANG - c.now) is None:
                raise Hang
        bit = 0 if c.level("TIP") == 0 else 1
        self.last = c.now
        await self.react()
        c.drive(WIRE[1 - bit], 0)
        self.last = c.now
        await self.wait(WIRE[bit], 1)
        await self.react()
        c.release(WIRE[1 - bit])
        self.last = c.now
        return bit

    async def send_bit(self, bit, rest):
        c = self.c
        await c.delay(c.rng.uniform(*rest))
        c.drive(WIRE[bit], 0)
        self.last = c.now
        await self.wait(WIRE[1 - bit], 0)
        await self.react()
        c.release(WIRE[bit])
        self.last = c.now
        await self.wait(WIRE[1 - bit], 1)

    # ---- packets
    async def take_byte(self, first=False):
        byte = 0
        for i in range(8):
            byte |= await self.take_bit(first and i == 0) << i
        return byte

    async def receive(self):
        """(machine ID, command, whether the sum is right)"""
        self.sending = None
        machine = await self.take_byte(True)
        command = await self.take_byte()
        length = await self.take_byte()
        length |= await self.take_byte() << 8
        good = True
        if command == DATA:
            total = 0
            for _ in range(length):
                total += await self.take_byte()
            check = await self.take_byte()
            check |= await self.take_byte() << 8
            good = check == total & 0xFFFF
        return machine, command, good

    async def send(self, command, data=None):
        self.sending = command, data
        packet = [TI, command, 0, 0]
        if data is not None:
            total = sum(data) & 0xFFFF
            packet = [TI, command, len(data) & 255, len(data) >> 8, *data, total & 255, total >> 8]
        for n, byte in enumerate(packet):
            for i in range(8):
                await self.send_bit(byte >> i & 1, self.REST if n or i else self.ANSWER)

    async def handle(self, packet):
        machine, command, good = packet
        if machine != PC:
            return
        if command == DATA:
            await self.send(ACK if good else ERR)
        elif command == READY:
            await self.send(ACK)
        elif command == VERSION:
            await self.send(ACK)
            self.asked = True
        elif command == CTS:
            await self.send(ACK)
            if self.asked:
                await self.send(DATA, self.version)
        elif command == ERR:
            if self.asked:
                await self.send(DATA, self.version)
        elif command == ACK:
            self.asked = False
