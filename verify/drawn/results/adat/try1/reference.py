"""The sender in Python, to test mytest.py. FAULT in the environment makes it wrong in one way."""
import os
from mytest import frame, T
FAULT = os.environ.get("FAULT", "")


class Reference:
    def __init__(self, c):
        self.c, self.user, self.rows, self.go = c, 0, [], False
        c.drive("OPT", 1 if FAULT == "high" else 0)

    async def main(self):
        c = self.c
        while not self.go:
            await c.delay(1000)
        cell = T * {"fast": .998, "drift": 1.00005}.get(FAULT, 1)
        t, level, n = c.now + 100, 0, 0
        while True:
            row = self.rows[n % len(self.rows)]
            bits = frame(self.user, row)
            if FAULT == "extra" and n == 9:
                bits += "0"
            if FAULT == "sync" and n == 0:
                bits = bits[5:] + "1"
            if FAULT == "reset":
                level = 0
                c.drive("OPT", 0)
            for i, b in enumerate(bits):
                if b == "1":
                    await c.until(t + i * cell + c.rng.uniform(-5, 5) * (4 if FAULT == "jitter" else 1))
                    level ^= 1
                    c.drive("OPT", level)
                    if FAULT == "spike" and n == 5 and i == 255:
                        await c.delay(8)
                        c.drive("OPT", level ^ 1)
                        await c.delay(8)
                        c.drive("OPT", level)
            t += len(bits) * cell
            n += 1

    async def do(self, command, *args):
        await self.c.delay(20_000)
        if command == "set_user":
            self.user = args[0] if FAULT != "user" else int(format(args[0], "04b")[::-1], 2)
        elif command == "set_table":
            self.rows = (self.rows if FAULT == "append" else []) + args[0]
        else:
            self.go = True
