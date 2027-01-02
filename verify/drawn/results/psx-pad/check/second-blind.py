"""A digital pad for the controller port of the PlayStation, written from TASK.md alone (second opinion for the judge)."""

NEVER = 1e12            # ns: a timeout that doesn't come

DAT_DELAY = 200         # falling edge of CLK to the new bit
ACK_DELAY = 10_000      # last rising edge of a byte to the fall of ACK
ACK_WIDTH = 4_000
LET_GO = 2_000          # last rising edge of an unknown second byte to letting go of DAT


class Over(Exception):
    """ATT has gone high."""


class Reference:
    def __init__(self, c):
        self.c = c
        self.buttons = 0xFFFF
        c.release("DAT")
        c.release("ACK")

    async def do(self, command, *args):
        assert command == "set_buttons", command
        self.buttons = args[0] & 0xFFFF

    async def main(self):
        c = self.c
        while True:
            await c.wait_level("ATT", 0, NEVER)
            try:
                await self.exchange(self.buttons)       # one value for the whole exchange
            except Over:
                pass
            c.release("DAT")
            c.release("ACK")
            await c.wait_level("ATT", 1, NEVER)

    async def exchange(self, value):
        got, t = await self.byte(None)
        if got != 0x01:
            return
        await self.ack(t)
        got, t = await self.byte(0x41)
        if got != 0x42:
            await self.pause(t + LET_GO)
            return
        await self.ack(t)
        for answer in (0x5A, value & 0xFF):
            _, t = await self.byte(answer)
            await self.ack(t)
        await self.byte(value >> 8)
        await self.c.rise("ATT", NEVER)                 # the last bit stays until the exchange is over

    async def clock(self, level):
        """The time of the next edge of CLK to this level."""
        while True:
            name, t = await self.c.edge(["ATT", "CLK"], "any", NEVER)
            if name == "ATT":
                raise Over
            if self.c.level("CLK") == level:
                return t

    async def byte(self, answer):
        """Eight bits both ways; answer None: DAT stays let go. Gives the byte and the time of its last rising edge."""
        c, got, t = self.c, 0, 0
        for i in range(8):
            t = await self.clock(0)
            if answer is not None:
                await c.until(t + DAT_DELAY)
                if answer >> i & 1:
                    c.release("DAT")
                else:
                    c.drive("DAT", 0)
            t = await self.clock(1)
            got |= c.level("CMD") << i
        return got, t

    async def pause(self, until):
        """Wait until this moment, unless ATT rises before."""
        if until > self.c.now and await self.c.rise("ATT", until - self.c.now) is not None:
            raise Over

    async def ack(self, t):
        await self.pause(t + ACK_DELAY)
        self.c.drive("ACK", 0)
        await self.pause(t + ACK_DELAY + ACK_WIDTH)
        self.c.release("ACK")
