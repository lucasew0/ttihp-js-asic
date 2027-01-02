"""The same master in Python, to test mytest.py. MUTANT=... in the environment makes it break one rule."""
import os
M, US, MS = os.environ.get("MUTANT", ""), 1e3, 1e6


class Reference:
    def __init__(self, c):
        self.c, self.free, self.first = c, 0, True
        c.drive("MOUT", 0)

    async def main(self):
        pass

    async def watch(self):
        while (t := await self.c.fall("SOUT", 90 * MS)) is not None:
            self.free = t + (100.6 if M != "pause" else 99.9) * MS
            
    async def do(self, command, *a):
        c = self.c
        kind, ident, value = {"status": lambda f: (0, 0, f << 8), "control_setpoint": lambda v: (1, 1, v), "boiler_temperature": lambda: (0, 25, 0)}[command](*a)
        await c.delay(0.1 * MS)
        while c.now < self.free or c.level("SOUT"):
            await c.delay(0.1 * MS)
        n = kind << 28 | ident << 16 | value
        n |= (bin(n).count("1") & 1) << 31
        if M == "noparity":
            n &= 0x7FFFFFFF
        half = {"fast": 449.9, "slow": 575.1}.get(M, c.rng.choice([450, 500, 575])) * US
        for ch in "1" + f"{n:032b}" + "1":
            c.drive("MOUT", int(ch)); await c.delay(half)
            c.drive("MOUT", 1 - int(ch)); await c.delay(half)
        end = c.now - half + 500 * US
        t = await c.rise("SOUT", end + (100.01 if M != "early" else 99.9) * MS - c.now)
        if t is None:
            return "NO-ANSWER", None
        c.start(self.watch())
        bits = ""
        await c.until(t + 250 * US)
        r = None
        while len(bits) < 34:                       # level a quarter before the middle, then an edge in the middle
            v = c.level("SOUT")
            e = await c.edge("SOUT", "any", (440 if bits else 400) * US)
            if e is None:
                return ("BAD-ANSWER", None) if M != "ignorecode" else ("ACK", 0)
            bits += str(v)
            await c.until(e + 740 * US)
        n = int(bits[1:33], 2)
        typ, good = n >> 28 & 7, kind | 4
        if M == "late":
            await c.until(t + 51 * MS)
        if (bits[33] != "1" and M != "nostop") or (bin(n).count("1") & 1 and M != "noparitycheck") or (n >> 16 & 255 != ident and M != "noid") or (typ not in (good, 6, 7) and M != "notype"):
            return "BAD-ANSWER", None
        return {6: "DATA-INVALID", 7: "UNKNOWN-DATAID"}.get(typ, "ACK"), (n & 0xFFFF if typ not in (6, 7) else None)
