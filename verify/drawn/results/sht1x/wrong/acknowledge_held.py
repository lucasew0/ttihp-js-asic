"""WRONG on purpose: lets go of DATA only after SCK has risen again. Otherwise a copy of reference.py."""

COMMAND = 0b00000101            # address 000, command 00101: measure relative humidity
POLY = 0x31                     # x^8 + x^5 + x^4 + 1

HIGH, LOW = 1000, 1000          # SCK, ns
CHANGE = 300                    # DATA changes so long after SCK's falling edge
SAMPLE = 500                    # DATA is read so long after SCK's rising edge
STEP = 500                      # between two edges of the transmission start
RESET_CLOCKS = 9


def crc_step(crc, byte):
    for i in range(7, -1, -1):
        top = crc >> 7 & 1
        crc = crc << 1 & 0xFF
        if top != byte >> i & 1:
            crc ^= POLY
    return crc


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
        """Open drain: pull low or let go"""
        if level:
            self.c.release("DATA")
        else:
            self.c.drive("DATA", 0)

    async def start(self):
        """Transmission start. Begins and ends with SCK low and DATA high"""
        c = self.c
        await c.delay(LOW)
        c.drive("SCK", 1)
        await c.delay(STEP)
        self.data(0)
        await c.delay(STEP)
        c.drive("SCK", 0)
        await c.delay(LOW)
        c.drive("SCK", 1)
        await c.delay(STEP)
        self.data(1)
        await c.delay(STEP)
        c.drive("SCK", 0)

    async def bit(self, level):
        """One clock, from falling edge to falling edge; gives the level of DATA in its high half"""
        c = self.c
        await c.delay(CHANGE)
        held, self.held = getattr(self, "held", False), False
        if not held:
            self.data(level)
        await c.delay(LOW - CHANGE)
        c.drive("SCK", 1)
        await c.delay(50)
        self.data(level)
        await c.delay(SAMPLE - 50)
        got = c.level("DATA")
        await c.delay(HIGH - SAMPLE)
        c.drive("SCK", 0)
        return got

    async def send(self, byte):
        """Gives True if the sensor acknowledged"""
        for i in range(7, -1, -1):
            await self.bit(byte >> i & 1)
        return await self.bit(1) == 0

    async def receive(self, ack):
        byte = 0
        for _ in range(8):
            byte = byte << 1 | await self.bit(1)
        await self.bit(0 if ack else 1)
        self.held = ack
        return byte

    async def reset(self):
        for _ in range(RESET_CLOCKS):
            await self.bit(1)
        await self.start()

    async def do(self, command, *args):
        assert command == "measure" and not args
        c = self.c
        await self.start()
        if not await self.send(COMMAND):
            await self.reset()
            return "no acknowledge"
        await c.delay(1000)                     # the acknowledge has to go away first
        await c.wait_level("DATA", 0)
        msb = await self.receive(True)
        lsb = await self.receive(True)
        check = await self.receive(False)
        crc = 0
        for byte in (COMMAND, msb, lsb):
            crc = crc_step(crc, byte)
        if reverse(crc) != check:
            return "crc wrong"
        return (msb << 8 | lsb) & 0xFFF
