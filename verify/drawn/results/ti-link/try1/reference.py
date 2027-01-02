"""The calculator in Python, only to test my judge. FAULT (environment) plants a mistake."""
import os
FAULT = os.environ.get("FAULT", "")
US, MS = 1e3, 1e6
W = ("TIP", "RING")


class Hang(Exception):
    pass


class Reference:
    def __init__(self, c):
        self.c, self.ver, self.state = c, [0] * 11, 0
        self.patience = {"impatient": 84e6, "patient": 112e6}.get(FAULT, 100e6)

    async def do(self, command, *args):
        self.ver = list(args[0])

    async def wait(self, name, level):
        c = self.c
        while c.level(name) != level:
            last = max(c._k.sig[n].log[-1][0] for n in W) - c._t0
            e = await c.edge(list(W), "any", max(0, last + self.patience - c.now))
            if e is None:
                raise Hang
        await c.delay(0.3 * US)

    async def high(self):
        await self.wait("TIP", 1)
        await self.wait("RING", 1)

    async def rx(self, first=False):
        c, v = self.c, 0
        for i in range(8):
            if c.level("TIP") and c.level("RING"):
                e = await c.edge(list(W), "fall", None if first and i == 0 else self.patience)
                if e is None:
                    raise Hang
            a, b = W if not c.level("TIP") else W[::-1]
            await c.delay(51 * US if FAULT == "slow ack" and c.rng.random() < .01 else c.rng.uniform(.1, 45) * US)
            c.drive(b, 0)
            await self.wait(a, 1)
            await c.delay(c.rng.uniform(.1, 45) * US)
            c.release(b)
            await self.high()
            v |= (a == "RING") << i
        return v

    async def tx(self, data):
        c = self.c
        for byte in data:
            for i in range(8):
                await c.delay((3 if FAULT == "short gap" else 6) * US)
                a, b = W[::-1] if byte >> i & 1 else W
                c.drive(a, 0)
                await self.wait(b, 0)
                c.release(a)
                await self.high()

    async def main(self):
        c = self.c
        while True:
            self.id = 0x23
            try:
                await self.packet()
            except Hang:
                if FAULT != "no release":
                    c.release("TIP"), c.release("RING")
                if self.id == 0x23 and FAULT != "remembers":
                    self.state = 0
                while not (c.level("TIP") and c.level("RING")) and FAULT != "new bit":
                    await c.edge(list(W), "rise")

    async def packet(self):
        mid = await self.rx(True)
        self.id = mid
        cmd, lo, hi = [await self.rx() for _ in range(3)]
        good = True
        if cmd == 0x15 and not (FAULT == "foreign data" and mid != 0x23):
            d = [await self.rx() for _ in range(lo | hi << 8)]
            s = await self.rx() | await self.rx() << 8
            good = (sum(d) ^ s) & (0xFF if FAULT == "8-bit sum" else 0xFFFF) == 0
        elif FAULT == "length" and lo | hi:
            [await self.rx() for _ in range(lo)]
        if mid != 0x23 and not (FAULT == "answers 73" and mid == 0x73):
            if FAULT == "foreign ends":
                self.state = 0
            return
        s = sum(self.ver) & 0xFFFF
        ver = [0x73, 0x15, 11, 0] + self.ver + [s & 255, s >> 8]
        ack = [0x73, 0x56, 0, 0]
        if cmd in (0x68, 0x2D) or cmd == 0x15 and good:
            await self.tx(ack)
            self.state = int(cmd == 0x2D)
        elif cmd == 0x15:
            await self.tx([0x73, 0x5A, 0, 0])
        elif cmd == 9 and self.state:
            await self.tx(ack)
            await self.tx(ver)
            self.state = 2
        elif cmd == 0x5A and self.state == 2:
            if FAULT == "ack on ERR":
                await self.tx(ack)
            await self.tx(ver)
        elif cmd == 0x56:
            self.state = 0
