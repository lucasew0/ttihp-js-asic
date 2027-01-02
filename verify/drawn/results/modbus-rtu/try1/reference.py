"""A server in Python, to test mytest.py. FAULT (from the environment) makes it break one rule."""
import os

from mytest import BIT, CHAR, crc, whole

FAULT = os.environ.get("FAULT", "")


class Reference:
    def __init__(self, c):
        self.c, self.regs, self.address = c, [0] * 16, None
        c.release("BUS")

    async def do(self, command, *args):
        if command == "set_address":
            self.address = args[0]
        elif command == "set_register":
            self.regs[args[0]] = args[1]
        else:
            return self.regs[args[0]]

    async def main(self):
        c = self.c
        limit = {"short": 0.84e6, "long": 2.2e6}.get(FAULT, 1.45e6)
        t = await c.fall("BUS")
        while True:
            got, fine = [], True
            while t is not None:
                v = 0
                for k in range(1, 10):
                    await c.until(t + (k + 0.5) * BIT)
                    v |= c.level("BUS") << k - 1
                fine &= bin(v).count("1") % 2 == 0 or FAULT == "parity"
                got.append(v & 255)
                end = t + CHAR
                t = await c.fall("BUS", end + limit - c.now)
            a = self.carry_out(bytes(got)) if fine and len(got) >= 4 and crc(got[:-2]) == bytes(got[-2:]) else None
            if a:
                await c.until(end + {"early": 1.9e6, "late": 10.3e6}.get(FAULT, 2.3e6))
                t = c.now
                for b in a:
                    for k, l in enumerate([0] + [b >> i & 1 for i in range(8)] + [bin(b).count("1") & 1, 1]):
                        await c.until(t + k * BIT * (1.012 if FAULT == "slow" else 1))
                        c.drive("BUS", l)
                    t += CHAR * (1.012 if FAULT == "slow" else 1)
                await c.until(t + (0.6e6 if FAULT == "hold" else 0))
                c.release("BUS")
            t = await c.fall("BUS")

    def carry_out(self, f):
        if f[0] not in (0, self.address):
            return None
        n, v = (f[2] << 8 | f[3], f[4] << 8 | f[5]) if len(f) == 8 else (0, 0)
        e = None
        if f[1] == 6:
            if n > 15:
                e = 2
            else:
                self.regs[n] = v
                a = f
        elif f[1] == 3:
            e = 3 if not 1 <= v <= 125 else 2 if n + v > 16 else None
            if FAULT == "order" and n + v > 16:
                e = 2
            if not e:
                a = whole([f[0], 3, 2 * v] + [x for q in self.regs[n:n + v] for x in (q >> 8, q & 255)])
        else:
            e = 1
        if f[0] == 0 and FAULT != "broadcast":
            return None
        return whole([f[0], f[1] | 0x80, e]) if e else a
