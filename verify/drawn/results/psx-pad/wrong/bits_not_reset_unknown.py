"""WRONG: after an unknown second byte it counts the bytes to their eighth bit, also when /ATT cuts one short, and so misses the next exchange. Otherwise as reference.py."""


class Reference:
    def __init__(self, c):
        self.c = c
        self.buttons, self.foreign = 0xFFFF, False
        c.release("DAT")
        c.release("ACK")

    def between(self, low, high):
        """A delay in ns, often close to one of the limits"""
        r = self.c.rng
        return r.choice([low, high, r.uniform(low, high), r.uniform(low, high)])

    async def do(self, command, *args):
        if command != "set_buttons":
            raise ValueError(command)
        await self.c.delay(self.c.rng.uniform(0, 100e3))
        self.buttons = args[0]

    async def main(self):
        c = self.c
        await c.wait_level("ATT", 1)
        while True:
            await c.fall("ATT")
            work = c.start(self.exchange())
            await c.rise("ATT")
            if self.foreign:
                await work
            work.cancel()
            await c.delay(self.between(50, 9_900))
            c.release("DAT")
            c.release("ACK")

    async def exchange(self):
        c = self.c
        buttons, self.foreign = self.buttons, False
        if await self.byte(None) != 0x01:
            return
        await self.ack()
        if await self.byte(0x41) != 0x42:
            await c.delay(self.between(1_010, 3_900))
            c.release("DAT")
            await self.skip()
            return
        await self.ack()
        await self.byte(0x5A)
        await self.ack()
        await self.byte(buttons & 0xFF)
        await self.ack()
        await self.byte(buttons >> 8)
        if c.rng.random() < 0.5:
            await c.delay(self.between(1_010, 9_900))
            c.release("DAT")

    async def skip(self):
        while self.c.level("ATT") == 0:
            name, _ = await self.c.edge(["ATT", "CLK"])
            if name == "CLK":
                self.foreign = True
                await self.c.rise("CLK")
                for _ in range(7):
                    await self.c.fall("CLK")
                    await self.c.rise("CLK")
                self.foreign = False

    async def byte(self, answer):
        """One byte both ways; answer None: leave DAT alone. Returns what came on CMD"""
        c, got = self.c, 0
        late = self.between(50, 990)
        for i in range(8):
            await c.fall("CLK")
            if answer is not None:
                await c.delay(late)
                if answer >> i & 1:
                    c.release("DAT")
                else:
                    c.drive("DAT", 0)
            await c.rise("CLK")
            got |= c.level("CMD") << i
        return got

    async def ack(self):
        c = self.c
        await c.delay(self.between(3_010, 99_900))
        c.drive("ACK", 0)
        await c.delay(self.between(2_010, 19_900))
        c.release("ACK")
