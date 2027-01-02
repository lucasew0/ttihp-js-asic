"""WRONG: when the 35 ms after the fall of /SELECT are over, only FF goes out until the next index. Otherwise as reference.py."""

OUTPUTS = ("/INDEX", "/TRACK00", "/READY", "/READDATA")


def crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ (0x1021 if crc & 0x8000 else 0)) & 0xFFFF
    return crc


class Reference:
    def __init__(self, c):
        self.c = c
        for name in OUTPUTS:
            c.release(name)
        self.contents = {}                  # (track, sector): (data, deleted)
        self.inserted = False
        self.head = 0
        self.index = False                  # the index hole is at the sensor
        self.lamp = False                   # what the track 00 sensor says
        self.selected = False
        self.since = 0.0

    # ------------------------------------------------------------------------------------------------ the host
    async def do(self, command, *args):
        if command == "write_sector":
            track, sector, data, deleted = args
            self.contents[track, sector] = (list(data), deleted)
        elif command == "insert":
            self.head, = args
            self.lamp = self.head == 0
            self.inserted = True
            self.c.start(self.rotate(self.c.now + self.c.rng.uniform(40.1e6, 59.9e6)))
            self.show()
        else:
            raise ValueError(command)

    # ------------------------------------------------------------------------------------------------ the status lines
    def put(self, name, low):
        if low:
            self.c.drive(name, 0)
        else:
            self.c.release(name)

    def show(self):
        on = self.selected and self.inserted
        self.put("/READY", on)
        self.put("/INDEX", on and self.index)
        self.put("/TRACK00", on and self.lamp)
        if not on:
            self.c.release("/READDATA")

    async def main(self):
        c = self.c
        c.start(self.steps())
        while True:
            level = c.level("/SELECT")
            self.selected = level == 0
            self.since = c.now + 34.9e6
            self.show()
            await c.edge("/SELECT")
            await c.delay(c.rng.uniform(40, 4000))

    async def steps(self):
        c = self.c
        while True:
            await c.fall("/STEP")
            await c.delay(40)
            if c.level("/SELECT") == 0 and self.inserted:
                if c.level("/DIR") == 0:
                    self.head += 1
                else:
                    self.head = max(0, self.head - 1)
                c.start(self.sense(self.head == 0))

    async def sense(self, lamp):
        await self.c.delay(self.c.rng.uniform(0, 4.9e6))
        self.lamp = lamp
        self.show()

    # ------------------------------------------------------------------------------------------------ the disk
    async def rotate(self, first):
        c, rng = self.c, self.c.rng
        period = rng.uniform(163.4e6, 169.9e6)
        half = 2000 * rng.uniform(0.981, 1.019)
        slow = 46 * 16 * (half - 2000)                  # the index mark comes so much later on a slow disk; both limits have to hold
        joint = rng.uniform(max(-95e3, -95e3 - slow), min(95e3, 95e3 - slow))
        width = rng.uniform(155, 245)
        c.start(self.hole(first, period))
        turn = 0
        while True:
            start = first + turn * period + joint
            turn += 1
            await self.turn(start, start + period - 1000, half, width)

    async def hole(self, t, period):
        while True:
            await self.c.until(t)
            self.index = True
            self.show()
            await self.c.delay(self.c.rng.uniform(1.25e6, 2.15e6))
            self.index = False
            self.show()
            t += period

    def layout(self):
        """(data, clock) of every byte of a turn; the contents are looked up when their turn comes"""
        def plain(n, byte):
            for _ in range(n):
                yield byte, 0xFF
        def block(mark, rest):
            crc = crc16([mark] + rest)
            yield mark, 0xC7
            for byte in rest + [crc >> 8, crc & 0xFF]:
                yield byte, 0xFF
        yield from plain(40, 0xFF)
        yield from plain(6, 0x00)
        yield 0xFC, 0xD7
        yield from plain(26, 0xFF)
        for sector in (1, 2, 3):
            yield from plain(6, 0x00)
            yield from block(0xFE, [self.head, 0, sector, 0])
            yield from plain(11, 0xFF)
            yield from plain(6, 0x00)
            data, deleted = self.contents.get((self.head, sector), ([0xE5] * 128, 0))
            yield from block(0xF8 if deleted else 0xFB, data)
            yield from plain(27, 0xFF)
        while True:
            yield 0xFF, 0xFF

    async def turn(self, start, end, half, width):
        c, rng = self.c, self.c.rng
        t = start
        await c.until(t - 200)
        for data, clock in self.layout():
            if t >= end:
                return
            if self.since > start:
                data, clock = 0xFF, 0xFF
            if self.selected:
                for i in range(7, -1, -1):
                    if clock >> i & 1:
                        await self.pulse(t + rng.uniform(-45, 45), end, width)
                    if data >> i & 1:
                        await self.pulse(t + half + rng.uniform(-45, 45), end, width)
                    t += 2 * half
            else:
                t += 16 * half
                await c.until(t - 100)

    async def pulse(self, t, end, width):
        c = self.c
        if t >= end or t < c.now:
            return
        await c.until(t)
        if self.selected:
            c.drive("/READDATA", 0)
            await c.delay(width)
            c.release("/READDATA")
