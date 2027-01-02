"""A second correct controller, for the fairness of the judge: in each run it draws its timing anew, often right at the limits of TASK.md.
It moves wires only in steps of 8.33 ns and sees them 40 ns late, like the chip."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import reference as r

TICK = 1e3 / 120
MS = 1e6


class Reference(r.Reference):
    def __init__(self, c):
        super().__init__(c)
        rng = c.rng
        self.seen = [(0.0, c.level("DATA"))]
        # low + high = period, 1800 to 2500; high 700 to 1800; low at least 700
        period = rng.choice([1800, 2500, 2000, rng.uniform(1800, 2500)])
        high = rng.choice([700, min(1800, period - 700), rng.uniform(700, min(1800, period - 700))])
        self.high = self.ticks(high, 700, 1800)
        self.low = self.ticks(period - self.high, 700, 2500 - self.high)
        if self.high + self.low < 1800:
            self.low += TICK
        self.change = rng.choice([self.up(10), self.down(self.low - 100), self.down(self.low / 2)])
        # where it looks at DATA, after the rising edge: from at once to the falling edge
        self.sample = rng.choice([0, self.high, self.down(self.high / 2)])
        self.pauses = rng.choice([0, 0, 50e3, 1.9 * MS])
        self.clocks = rng.choice([9, 9, 10, 16, 64])
        self.host = rng.choice([0, 1 * MS, 4.9 * MS])

    @staticmethod
    def up(ns):
        return math.ceil(ns / TICK - 1e-6) * TICK

    @staticmethod
    def down(ns):
        return math.floor(ns / TICK + 1e-6) * TICK

    def ticks(self, ns, least, most):
        return max(self.up(least), min(self.down(most), self.up(ns)))

    async def main(self):
        while True:
            t = await self.c.edge("DATA")
            self.seen.append((t, self.c.level("DATA")))

    def late(self):
        """DATA as it was 40 ns ago"""
        return [v for t, v in self.seen if t <= self.c.now - 40][-1]

    async def pause(self):
        """Longer than needed with SCK low"""
        await self.c.delay(self.down(self.c.rng.choice([0, 1]) * self.pauses))

    def step(self):
        return self.up(self.c.rng.choice([250, 250, 600, 5000]))

    async def start(self):
        c = self.c
        await c.delay(self.up(700))
        for first, second in ((1, 0), (0, 1)):
            c.drive("SCK", 1)
            a, b = self.step(), self.step()
            await c.delay(a)
            self.data(second)
            await c.delay(max(b, self.up(700) - a))
            c.drive("SCK", 0)
            if first:
                await c.delay(self.up(self.c.rng.choice([700, 700, 20e3])))

    async def bit(self, level):
        c = self.c
        await c.delay(self.change)
        self.data(level)
        await c.delay(self.low - self.change)
        c.drive("SCK", 1)
        await c.delay(self.sample)
        got = self.late()
        await c.delay(self.high - self.sample)
        c.drive("SCK", 0)
        return got

    async def send(self, byte):
        await self.pause()
        return await super().send(byte)

    async def receive(self, ack):
        await self.pause()
        return await super().receive(ack)

    async def reset(self):
        await self.pause()
        for _ in range(self.clocks):
            await self.bit(1)
        await self.pause()
        await self.start()

    async def do(self, command, *args):
        assert command == "measure" and not args
        c = self.c
        await c.delay(self.host)
        await self.start()
        if not await self.send(r.COMMAND):
            await self.reset()
            await c.delay(self.host)
            return "no acknowledge"
        await c.delay(self.up(540))                    # 500 ns until the sensor has let go, 40 ns until that is seen
        await c.wait_level("DATA", 0)
        await c.delay(self.up(40))
        msb, lsb = await self.receive(True), await self.receive(True)
        check = await self.receive(False)
        await c.delay(self.host)
        crc = 0
        for byte in (r.COMMAND, msb, lsb):
            crc = r.crc_step(crc, byte)
        return (msb << 8 | lsb) & 0xFFF if r.reverse(crc) == check else "crc wrong"
