"""A second EPP host, written from TASK.md alone."""

LINES = [f"AD{i}" for i in range(8)]
TIMEOUT = 11_000        # the page allows 10 to 12 us
SLOWEST = (0, 100, 1_000, 9_900)   # longest answer time of this chip, one per run


class Timeout(Exception):
    pass


class Reference:
    def __init__(self, c):
        self.c = c
        self.slowest = c.rng.choice(SLOWEST)
        self.rest()

    def rest(self):
        for name in ("nADDRSTB", "nDATASTB", "nWRITE", "nRESET"):
            self.c.drive(name, 1)
        for name in LINES:
            self.c.release(name)

    async def main(self):
        pass

    async def pause(self):
        if self.slowest:
            await self.c.delay(self.c.rng.uniform(0, self.slowest))

    async def wait_for(self, level):
        if self.c.level("nWAIT") != level:
            await self.c.wait_level("nWAIT", level, TIMEOUT)
            if self.c.level("nWAIT") != level:
                raise Timeout

    async def cycle(self, strobe, value=None):
        """One cycle; value None means read. Returns the byte read."""
        c = self.c
        await self.wait_for(0)
        await self.pause()
        if value is None:
            for name in LINES:
                c.release(name)
            c.drive("nWRITE", 1)
        else:
            c.drive("nWRITE", 0)
            for i, name in enumerate(LINES):
                c.drive(name, value >> i & 1)
        c.drive(strobe, 0)
        await self.wait_for(1)          # a timeout here ends in rest(), which raises the strobe first
        await self.pause()
        got = sum(c.level(name) << i for i, name in enumerate(LINES))
        c.drive(strobe, 1)
        await self.wait_for(0)
        return got

    async def do(self, command, *args):
        try:
            if command == "write_address":
                await self.cycle("nADDRSTB", args[0])
                return "ok"
            if command == "read_address":
                return await self.cycle("nADDRSTB")
            if command == "write_data":
                for value in args[0]:
                    await self.cycle("nDATASTB", value)
                return "ok"
            if command == "read_data":
                return [await self.cycle("nDATASTB") for _ in range(args[0])]
            raise ValueError(command)
        except Timeout:
            return "timeout"
        finally:
            self.rest()
