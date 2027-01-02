"""A pad in Python, to test mytest.py without the chip. BUG (environment) plants a mistake."""
import os
BUG = os.environ.get("BUG", "")


class Reference:
    def __init__(self, c):
        self.c, self.v, self.pulse = c, 0xFFFF, False
        c.release("DAT"); c.release("ACK")

    async def do(self, command, *args):
        self.v = args[0]

    async def main(self):
        c = self.c
        while True:
            await c.wait_level("ATT", 1)
            await c.fall("ATT")
            t = c.start(self.one())
            await c.rise("ATT")
            while self.pulse and BUG != "cut ack":
                await c.delay(100)          # a pulse that has begun is finished
            if BUG != "no abort":
                t.cancel()
            if BUG != "keeps dat":
                c.release("DAT")
            c.release("ACK")

    async def one(self):
        c = self.c
        v = self.v
        for n in range(5):
            out = [0xFF, 0x41, 0x5A, v & 255, v >> 8][n]
            got = 0
            for i in range(8):
                await c.fall("CLK")
                if BUG == "late":
                    await c.delay(1100)
                c.release("DAT") if out >> i & 1 else c.drive("DAT", 0)
                await c.rise("CLK")
                got |= c.level("CMD") << i
            await c.delay(900 if BUG == "short last" else 1500)
            if BUG != "holds on":
                c.release("DAT")
            if BUG == "torn" and n == 3:
                v = self.v
            if n == 0 and got != 1 and BUG != "any address":
                return
            if n == 1 and got != 0x42 and BUG != "any second":
                return
            if n == 4 and BUG != "fifth ack":
                return
            await c.delay(1000 if BUG == "early ack" else 5000)
            c.drive("ACK", 0)
            self.pulse = True
            await c.delay(1500 if BUG == "short ack" else 21_000 if BUG == "long ack" else 2100)
            c.release("ACK")
            self.pulse = False
