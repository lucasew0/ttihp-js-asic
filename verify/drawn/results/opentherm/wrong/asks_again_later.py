"""Repeats the request by itself when no command has come 101 ms after an answer."""

US, MS = 1e3, 1e6
READ_DATA, WRITE_DATA, READ_ACK, WRITE_ACK, DATA_INVALID, UNKNOWN_ID = 0, 1, 4, 5, 6, 7

HIGH, LOW = 500 * US, 500 * US          # the high and the low halves that it sends
SHORT = 737 * US                        # an edge before this, after the last one, is half a bit away
LONG = 1250 * US                        # later than this: an edge is missing
TIMEOUT = 101 * MS                      # from the end of the request
PAUSE = 100 * MS + 20 * US              # from the end of the last frame


class Reference:
    def __init__(self, c):
        self.c = c
        self.free = 0.0                 # the next request may not begin before
        c.drive("MOUT", 0)

    async def main(self):
        self.busy, self.word = True, None
        while True:
            await self.c.delay(50 * US)
            if not self.busy and self.word and self.c.now >= self.free + MS:
                word, self.word = self.word, None
                await self.send(word)

    async def do(self, command, *args):
        if command == "status":
            return await self.exchange(READ_DATA, 0, args[0] << 8, READ_ACK)
        if command == "boiler_temperature":
            return await self.exchange(READ_DATA, 25, 0, READ_ACK)
        if command == "control_setpoint":
            return await self.exchange(WRITE_DATA, 1, args[0], WRITE_ACK)
        raise ValueError(command)

    async def exchange(self, kind, ident, value, ack):
        c = self.c
        f = kind << 28 | ident << 16 | value
        f |= (bin(f).count("1") & 1) << 31
        self.busy = True
        await c.until(self.free)
        end = await self.send([1] + [f >> i & 1 for i in range(31, -1, -1)] + [1])
        t = await c.rise("SOUT", end + TIMEOUT - c.now)
        if t is None:
            return "NO-ANSWER", None
        bits = await self.receive(t)
        await self.quiet()
        self.busy, self.word = False, [1] + [f >> i & 1 for i in range(31, -1, -1)] + [1]
        if bits is None or bits[33] != 1:
            return "BAD-ANSWER", None
        f = int("".join(map(str, bits[1:33])), 2)
        if bin(f).count("1") & 1:
            return "BAD-ANSWER", None
        kind = f >> 28 & 7
        if f >> 16 & 255 != ident:
            return "BAD-ANSWER", None
        if kind == DATA_INVALID:
            return "DATA-INVALID", None
        if kind == UNKNOWN_ID:
            return "UNKNOWN-DATAID", None
        if kind != ack:
            return "BAD-ANSWER", None
        return "ACK", f & 0xFFFF

    async def send(self, bits):
        """Gives the end of the frame"""
        c, t = self.c, self.c.now
        for b in bits:
            for level in (1, 0) if b else (0, 1):
                c.drive("MOUT", level)
                t += HIGH if level else LOW
                await c.until(t)
        c.drive("MOUT", 0)
        return t

    async def receive(self, start):
        """The 34 bits of an answer that rose at `start`, or None if the line code is broken"""
        c, bits = self.c, [1]
        mid = await c.fall("SOUT", SHORT)
        if mid is None:
            return None
        while len(bits) < 34:
            e = await c.edge("SOUT", "any", LONG)
            if e is None:
                return None
            if e - mid < SHORT:                             # between two bits; the middle has to follow
                e = await c.edge("SOUT", "any", SHORT)
                if e is None:
                    return None
            mid = e
            bits.append(1 - c.level("SOUT"))
        return bits

    async def quiet(self):
        """Wait until the answer is over, whatever it was, and count the pause from its last fall"""
        c = self.c
        last = c.now
        while c.level("SOUT") or c.now - last < 3 * MS:
            e = await c.edge("SOUT", "any", 3 * MS)
            if e is None:
                break
            last = e
        self.free = last + 500 * US + PAUSE
