"""Second reference for the SHT1x controller, written from TASK.md and BENCH.md alone."""

HALF = 1000.0          # ns, half a clock: 500 kHz
MOVE = 300.0           # ns after a falling edge of SCK at which the chip changes DATA
STEP = 500.0           # ns between edges inside the transmission start
COMMAND = 0x05
FOREVER = 1e12


def crc8(data):
    reg = 0
    for byte in data:
        for i in range(7, -1, -1):
            differs = ((byte >> i) & 1) != (reg >> 7)
            reg = (reg << 1) & 0xFF
            if differs:
                reg ^= 0x31
    return reg


def reverse(byte):
    return int(f"{byte:08b}"[::-1], 2)


class Reference:
    def __init__(self, c):
        self.c = c
        c.drive("SCK", 0)
        c.release("DATA")

    async def main(self):
        pass

    def data(self, level):
        if level:
            self.c.release("DATA")
        else:
            self.c.drive("DATA", 0)

    async def start(self):
        """From SCK low and DATA high to SCK low and DATA high."""
        c = self.c
        for wire, level in (("SCK", 1), ("DATA", 0), ("SCK", 0), (None, 0),
                            ("SCK", 1), ("DATA", 1), ("SCK", 0)):
            if wire == "SCK":
                c.drive("SCK", level)
            elif wire == "DATA":
                self.data(level)
            await c.delay(STEP)
        await c.delay(HALF - STEP)                     # SCK low long enough, also if the next exchange begins at once

    async def clock(self, level):
        """One clock, begun just after a falling edge (or at rest) and ended at the next one. Gives DATA, read while SCK is high."""
        c = self.c
        await c.delay(MOVE)
        self.data(level)
        await c.delay(HALF - MOVE)
        c.drive("SCK", 1)
        await c.delay(HALF / 2)
        seen = c.level("DATA")
        await c.delay(HALF / 2)
        c.drive("SCK", 0)
        return seen

    async def read_byte(self, acknowledge):
        byte = 0
        for _ in range(8):
            byte = byte << 1 | await self.clock(1)
        await self.clock(0 if acknowledge else 1)
        return byte

    async def measure(self):
        c = self.c
        await self.start()
        for i in range(7, -1, -1):
            await self.clock(COMMAND >> i & 1)
        if await self.clock(1):
            for _ in range(9):
                await self.clock(1)
            await c.delay(HALF)
            await self.start()
            return "no acknowledge"
        await c.delay(HALF)                            # the acknowledge ends within 500 ns
        await c.wait_level("DATA", 1, FOREVER)
        await c.wait_level("DATA", 0, FOREVER)
        first = await self.read_byte(True)
        second = await self.read_byte(True)
        check = await self.read_byte(False)
        await c.delay(HALF)
        if reverse(crc8([COMMAND, first, second])) != check:
            return "crc wrong"
        return (first << 8 | second) & 0xFFF

    async def do(self, command, *args):
        if command != "measure":
            raise ValueError(command)
        return await self.measure()
