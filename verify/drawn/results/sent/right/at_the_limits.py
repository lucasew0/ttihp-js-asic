"""RIGHT, but at the limits of what TASK.md allows: it sees edges up to 40 ns late and in steps of 8.33 ns, its borders between kinds of pulse lie
anywhere in the gaps that the task leaves, and a message is ready only after 0.98 ms"""

import math

T = [0, 13, 7, 10, 14, 3, 9, 4, 1, 12, 6, 11, 15, 2, 8, 5]
STEP = 1e3 / 120


class Reference:
    def __init__(self, c):
        self.c, self.queue = c, []
        c.release("SENT")
        self.low, self.high = c.rng.choice([122.6e3, 134.3e3]), c.rng.choice([201.7e3, 209.9e3])
        self.limit = c.rng.choice([0.0147, 0.0165])

    def seen(self, t):
        return math.ceil((t + self.c.rng.uniform(0, 40 - STEP)) / STEP) * STEP

    async def main(self):
        before, tick, n, same = None, None, [], True
        last = self.seen(await self.c.fall("SENT"))
        while True:
            now = self.seen(await self.c.fall("SENT"))
            ns, last = now - last, now
            if self.low < ns < self.high:
                same = before is None or abs(ns / before - 1) < self.limit
                before, tick, n = ns, ns / 56, []
            elif tick:
                v = math.floor(ns / tick + 0.5) - 12
                n.append(v)
                if not 0 <= v <= 15:
                    tick = None
                elif len(n) == 8:
                    tick, c = None, 5
                    for x in n[1:7] + [0]:
                        c = T[c] ^ x
                    if c == n[7] and same:
                        self.c.start(self.ready([n[0], n[1] * 256 + n[2] * 16 + n[3], n[6] * 256 + n[5] * 16 + n[4]]))

    async def ready(self, m):
        await self.c.delay(0.98e6)
        self.queue.append(m)

    async def do(self, command, *args):
        await self.c.delay(self.c.rng.uniform(0, 1e6))
        return self.queue.pop(0) if self.queue else None
