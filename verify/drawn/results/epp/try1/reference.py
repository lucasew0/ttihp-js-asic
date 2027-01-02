"""The host written in Python, to test mytest.py. MUTANT=name breaks one rule."""
import os
M = os.environ.get("MUTANT", "")
AD = [f"AD{i}" for i in range(8)]


class Reference:
    def __init__(self, c):
        self.c = c
        for o in ("nWRITE", "nDATASTB", "nADDRSTB", "nRESET"):
            c.drive(o, 1)
        for a in AD:
            c.release(a)

    async def main(self):
        while True:
            await self.c.delay(1e6)

    async def do(self, command, *args):
        c, write = self.c, command.startswith("write")
        s = "nADDRSTB" if "address" in command else "nDATASTB"
        data = list(args[0]) if command == "write_data" else [args[0]] if write else [None] * (args[0] if args else 1)
        await c.delay(c.rng.uniform(0, 20000))
        got, ok = [], True
        if M == "early" and write:
            c.drive("nWRITE", 0)
        if await c.wait_level("nWAIT", 0, 11000) is None:
            c.drive("nWRITE", 1)
            return "timeout"
        for k, v in enumerate(data):
            if write:
                c.drive("nWRITE", 0)
                for i, a in enumerate(AD):
                    if M == "ones" and v >> i & 1:
                        c.release(a)
                    else:
                        c.drive(a, v >> i & 1)
            c.drive(s, 0)
            ok = await c.wait_level("nWAIT", 1, 9000 if M == "short" else 12500 if M == "long" else 11000) is not None
            if ok:
                await c.delay(0 if M != "lazy" else 10500)
                x = sum(c.level(a) << i for i, a in enumerate(AD))
                if M == "late":
                    c.drive(s, 1)
                    await c.delay(5)
                    x = sum(c.level(a) << i for i, a in enumerate(AD))
                got.append(x)
            c.drive(s, 1)
            if not ok:
                break
            if M == "hold" and write:
                for a in AD:
                    c.release(a)
            ok = await c.wait_level("nWAIT", 0, 9990 if M == "giveup" else 11000) is not None
            if not ok:
                break
        if M != "rest":
            for a in AD:
                c.release(a)
        c.drive("nWRITE", 1)
        if M == "blind" and ok is False and got:
            ok = True
        return "timeout" if not ok else "ok" if write else got[0] if command == "read_address" else got
