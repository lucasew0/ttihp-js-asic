"""A device in Python, only to test mytest.py. BUG=name in the environment makes it wrong in one way."""
import os
BUG = os.environ.get("BUG", "")


class Reference:
    def __init__(self, c):
        self.c, self.new, self.result, self.queue = c, None, None, []

    async def main(self):
        c = self.c

        def put(name, level):
            c.release(name) if level else c.drive(name, 0)
        while self.new is None:
            await c.delay(1000)
        low, high = {"lowshort": (4650, 5600), "highshort": (5800, 4350), "fast": (4900, 5050), "slow": (5300, 5250)}.get(BUG, (5100, 5100))
        cur, first, n = self.new, True, 0
        pre = {"pre4": 4, "pre25": 25}.get(BUG, 5 + c.rng.randrange(20))
        loads = [0] * pre + [1]
        datas = [1] * (pre + 1)
        nxt, bits = self.new, []
        while True:
            for k, (l, d) in enumerate(zip(loads, datas)):
                if not (first and k == 0):
                    put("SCLOCK", 1)
                if BUG != "latedata":
                    put("SLOAD", l), put("SDATAOUT", d)
                    await c.delay(high)
                else:
                    await c.delay(high - 150)
                    put("SLOAD", l), put("SDATAOUT", d)
                    await c.delay(150)
                if BUG == "samplelate":
                    put("SCLOCK", 0)
                    await c.delay(4500)
                    bits.append(c.level("SDATAIN"))
                    await c.delay(low - 4500)
                    continue
                if BUG == "sampleearly":
                    pass
                bits.append(c.level("SDATAIN"))
                put("SCLOCK", 0)
                if BUG == "glitch" and n == 5 and k == 3:
                    await c.delay(1000)
                    put("SDATAOUT", 1 - d)
                    await c.delay(50)
                    put("SDATAOUT", d)
                    await c.delay(low - 1050)
                elif BUG == "pause" and n == 30 and k == 11:
                    await c.delay(low + 600)
                else:
                    await c.delay(low)
                if BUG == "running":
                    self.keep(bits + [0] * 12, first)
            if not first or BUG == "nonone":
                self.keep((bits + [0] * 12)[:12], False)
            bits, first, n = [], False, n + 1
            self.queue.append(self.new)
            lag = {"lag2": 2, "lag3": 3}.get(BUG, 0)
            cur = self.queue[max(0, len(self.queue) - 1 - lag)]
            lamps, p = cur
            if BUG == "mixture":
                p = self.queue[max(0, len(self.queue) - 2)][1]
            loads = [p >> i & 1 for i in range(4)] + [0] * 7 + [1]
            datas = [x >> i & 1 for x in lamps for i in range(3)]

    def keep(self, b, first):
        if not first:
            self.result = [b[i] | b[i + 1] << 1 | b[i + 2] << 2 for i in (0, 3, 6, 9)]

    async def do(self, command, *args):
        if command == "read_inputs":
            return self.result
        self.new = args
