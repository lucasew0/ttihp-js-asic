"""The controller in Python, to test mytest.py. BUG picks a mistake that the test has to find."""
import os
BUG = os.environ.get("BUG", "")


class Reference:
    def __init__(self, c):
        self.c, self.state = c, (0, 0, 0, 0)
        c.release("DATA")

    async def main(self):
        c = self.c
        bits = []
        while True:
            t = await c.fall("DATA", 50_000)
            if t is None:
                if BUG != "leftover":
                    bits = []
                continue
            up = await c.rise("DATA")
            bits.append(up - t < 2000)
            if BUG == "eight" and len(bits) == 8:
                bits.append(True)
            if len(bits) == 9:
                v = int("".join("01"[b] for b in bits[:8]), 2)
                bits = []
                ans = {0: (5, 0, 2), 255: (5, 0, 2), 1: self.state}.get(v, (0,) if BUG == "unknown" else None)
                if ans:
                    await c.delay({"early": 1400, "late": 10_100}.get(BUG, c.rng.uniform(1510, 9990)))
                    for b in "".join(f"{x:08b}" for x in ans):
                        c.drive("DATA", 0)
                        low = {"0": 3000, "1": 1000}[b] + (260 if BUG == "low" else 0)
                        await c.delay(low)
                        c.release("DATA")
                        await c.delay((4260 if BUG == "slow" else 4000) - low)
                    c.drive("DATA", 0)
                    await c.delay(1000 if BUG == "stop" else 2000)
                    c.release("DATA")
                    if BUG == "extra":
                        await c.delay(20_000)
                        c.drive("DATA", 0)
                        await c.delay(500)
                        c.release("DATA")

    async def do(self, command, b, x, y):
        await self.c.delay(20_000)
        if BUG != "state":
            self.state = (b >> 8, b & 255, x & 255, y & 255)
