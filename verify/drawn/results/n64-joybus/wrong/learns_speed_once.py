"""A Nintendo 64 controller without a pak, as TASK.md describes it. It sees the line up to 40 ns late and moves it in steps of 8.33 ns,
and it draws its own times anew for every answer from all that the task allows."""

import math

STEP = 1e3 / 120
INFO = [0x05, 0x00, 0x02]


class Reference:
    def __init__(self, c):
        self.c = c
        self.state = [0, 0, 0, 0]
        c.release("DATA")

    async def do(self, command, *args):
        if command != "set_state":
            raise ValueError(command)
        buttons, x, y = args
        self.state = [buttons >> 8, buttons & 0xFF, x & 0xFF, y & 0xFF]

    async def tick(self, t):
        """Until the first step of the clock at or after t"""
        await self.c.until(math.ceil(t / STEP - 1e-6) * STEP)

    async def main(self):
        c, bits = self.c, []
        while True:
            fall = await c.fall("DATA", 50_000)
            if fall is None:                        # the line is at rest: whatever came before is over
                bits = []
                continue
            rise = await c.rise("DATA")
            if len(bits) < 8:
                if not bits:
                    first, period = fall, 4000
                elif len(bits) == 1:
                    period = fall - first
                bits.append(int(rise < first + period * len(bits) + 2000))
                continue
            command = 0                             # eight bits, and this was the stop bit
            for b in bits:
                command = command << 1 | b
            bits = []
            await self.reply(command, rise)

    async def reply(self, command, rise):
        if command in (0x00, 0xFF):
            await self.send(INFO, rise)
        elif command == 0x01:
            await self.send(self.state, rise)

    async def send(self, data, rise):
        c, r = self.c, self.c.rng
        seen = rise + r.uniform(0, 40)
        delay = r.choice([1500, 9940, r.uniform(1500, 9940)])
        short, long, stop, period = (r.choice([a, b, r.uniform(a, b)]) for a, b in ((750, 1241), (2750, 3241), (1750, 2241), (3750, 4241)))
        bits = [byte >> i & 1 for byte in data for i in range(7, -1, -1)]
        await self.tick(seen + delay)
        for b in bits:
            fall = c.now
            c.drive("DATA", 0)
            await self.tick(fall + (short if b else long))
            c.release("DATA")
            await self.tick(fall + period)
        fall = c.now
        c.drive("DATA", 0)
        await self.tick(fall + stop)
        c.release("DATA")
