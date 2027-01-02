"""The receiver in Python, to test mytest.py (written apart from its model)"""
T = [0, 13, 7, 10, 14, 3, 9, 4, 1, 12, 6, 11, 15, 2, 8, 5]


class Reference:
    def __init__(self, c):
        self.c, self.out = c, []

    async def main(self):
        last = await self.c.fall("SENT")
        prev, got = None, []
        live = False
        while True:
            t = await self.c.fall("SENT")
            n, last = t - last, t
            if 128_000 < n < 206_000:
                live = prev is None or abs(n / prev - 1) <= 1 / 64
                prev, got = n, []
            elif live:
                k = int(n / prev * 56 + 0.5) - 12
                got.append(k)
                live = 0 <= k <= 15 and len(got) < 8
                if 0 <= k <= 15 and len(got) == 8:
                    c = 5
                    for x in got[1:7] + [0]:
                        c = T[c] ^ x
                    if c == k:
                        s, a, b, d, e, f, g, _ = got
                        self.out.append((s, a * 256 + b * 16 + d, g * 256 + f * 16 + e))

    async def do(self, command):
        await self.c.delay(50_000)
        return self.out.pop(0) if self.out else None
