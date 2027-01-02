"""The controller in Python, to test mytest.py without the chip. MUT=name makes one mistake that the judge has to find."""
import os

MUT = os.environ.get("MUT", "")
US = 1000.0


def crc(data):
    r = 0
    for b in data:
        for i in range(7, -1, -1):
            d = (r >> 7 ^ b >> i) & 1
            r = (r << 1 & 255) ^ (0x31 if d else 0)
    return int(f"{r:08b}"[::-1], 2)


class Reference:
    def __init__(self, c):
        self.c = c
        c.drive("SCK", 0)
        c.release("DATA")

    async def main(self):
        while True:
            await self.c.delay(1e9)

    def data(self, v):
        if v:
            self.c.release("DATA")
        else:
            self.c.drive("DATA", 0)

    async def start(self):
        c = self.c
        seq = [("SCK", 1), ("DATA", 0), ("SCK", 0), ("SCK", 1), ("DATA", 1), ("SCK", 0)]
        for i, (n, v) in enumerate(seq):
            if n == "SCK":
                c.drive("SCK", v)
            else:
                self.data(v)
            await c.delay(200 if MUT == "start hold" and i == 0 else 600 if MUT == "start low" and i == 2 else 800)

    async def clock(self, out, ack=False):
        c = self.c
        await c.delay(0 if MUT == "data with edge" else 100)
        self.data(out)
        await c.delay(1700 if MUT == "slow clock" else 550 if MUT == "low short" else 900)
        if MUT == "late data" and ack:
            self.data(1)
        c.drive("SCK", 1)
        await c.delay(500)
        got = c.level("DATA")
        await c.delay(1400 if MUT == "high long" else 500)
        if MUT == "ack early release" and ack:
            self.data(1)
        c.drive("SCK", 0)
        return got

    async def byte(self, v, ack):
        r = 0
        for i in range(7, -1, -1):
            r = r << 1 | await self.clock(v >> i & 1)
        return r, await self.clock(ack, not ack)

    async def do(self, command):
        c = self.c
        if MUT == "late begin":
            await c.delay(5.2e6)
        await self.start()
        _, n = await self.byte(3 if MUT == "command" else 5, 1)
        if n:
            k = {"reset 8": 8, "reset 9": 9, "reset 64": 64, "reset 65": 65}.get(MUT, 12)
            if MUT != "no reset":
                for _ in range(k):
                    await self.clock(1)
                await c.delay(900)
                if MUT != "no start":
                    await self.start()
            return "no acknowledge"
        if MUT != "ready early":
            await c.delay(600)
        if MUT == "pull in measurement":
            await c.delay(1e6), self.data(0), await c.delay(1000), self.data(1)
        while c.level("DATA"):
            await c.fall("DATA", 1e8)
        if MUT == "slow begin":
            await c.delay(2.1e6)
        a, _ = await self.byte(255, 0)
        b, _ = await self.byte(255, 1 if MUT == "no second ack" else 0)
        s, _ = await self.byte(255, 0 if MUT == "third ack" else 1)
        if MUT == "extra clock":
            await self.clock(1)
        await c.delay(5.2e6 if MUT == "late result" else 1000)
        if s != crc([5, a, b]) and MUT != "no crc":
            return "crc wrong" if MUT != "retry" else await self.do(command)
        return a << 8 | b
