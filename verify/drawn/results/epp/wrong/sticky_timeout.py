"""WRONG on purpose: the mark of a timeout is not cleared for the next command. Otherwise a copy of reference.py."""

AD = [f"AD{i}" for i in range(8)]
STROBE = {"data": "nDATASTB", "address": "nADDRSTB"}


class Timeout(Exception):
    pass


class Reference:
    def __init__(self, c):
        self.c = c
        for n in ("nWRITE", "nDATASTB", "nADDRSTB", "nRESET"):
            c.drive(n, 1)
        self.release()
        self.pace = c.rng.choice([(0, 0), (40, 100), (40, 400), (100, 2_000), (5_000, 9_900)])      # ns from an edge to the answer
        self.patience = c.rng.choice([10_000, 11_000, 12_000, c.rng.uniform(10_000, 12_000)])       # ns without an answer

    async def main(self):
        pass

    def put(self, value):
        for i, n in enumerate(AD):
            self.c.drive(n, value >> i & 1)

    def get(self):
        return sum(self.c.level(n) << i for i, n in enumerate(AD))

    def release(self):
        for n in AD:
            self.c.release(n)

    async def react(self):
        await self.c.delay(self.c.rng.uniform(*self.pace))

    async def cycle(self, kind, value=None):
        """One cycle; a write if there is a value, else a read, which returns the byte"""
        c, strobe, write = self.c, STROBE[kind], value is not None
        if await c.wait_level("nWAIT", 0, self.patience) is None:
            raise Timeout
        await self.react()
        if write:
            c.drive("nWRITE", 0)
            self.put(value)
        else:
            self.release()
            c.drive("nWRITE", 1)
        c.drive(strobe, 0)
        if await c.wait_level("nWAIT", 1, self.patience) is None:
            c.drive(strobe, 1)
            raise Timeout
        await self.react()
        got = self.get()
        c.drive(strobe, 1)
        if await c.wait_level("nWAIT", 0, self.patience) is None:
            raise Timeout
        return got

    def rest(self):
        self.release()
        self.c.drive("nWRITE", 1)

    async def do(self, command, *args):
        result = await self.do_it(command, *args)
        if getattr(self, "late", False):
            self.late = False
            return "timeout"
        self.late = result == "timeout"
        return result

    async def do_it(self, command, *args):
        try:
            if command == "write_address":
                await self.cycle("address", args[0])
                return "ok"
            if command == "read_address":
                return await self.cycle("address")
            if command == "write_data":
                for v in args[0]:
                    await self.cycle("data", v)
                return "ok"
            if command == "read_data":
                return [await self.cycle("data") for _ in range(args[0])]
            raise ValueError(command)
        except Timeout:
            return "timeout"
        finally:
            self.rest()
