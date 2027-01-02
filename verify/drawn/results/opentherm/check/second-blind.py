"""OpenTherm master, written from TASK.md and BENCH.md alone (the blind step)."""

MS = 1e6
US = 1e3
HALF = 500 * US

READ, WRITE = 0, 1
NAMES = {4: "ACK", 5: "ACK", 6: "DATA-INVALID", 7: "UNKNOWN-DATAID"}


def request(kind, ident, value):
    word = kind << 28 | ident << 16 | value
    return word | (bin(word).count("1") & 1) << 31


class Reference:
    def __init__(self, c):
        self.c = c
        c.drive("MOUT", 0)
        self.last_fall = None                       # of SOUT, whatever it belongs to

    async def main(self):
        while True:
            t = await self.c.fall("SOUT", 1e12)
            if t is not None:
                self.last_fall = t

    async def send(self, word):
        """Sends 34 bits and returns the end of the frame."""
        c = self.c
        t = c.now
        fall = t
        for bit in [1] + [word >> n & 1 for n in range(31, -1, -1)] + [1]:
            for level in (bit, 1 - bit):
                await c.until(t)
                if c.level("MOUT") and not level:
                    fall = t
                c.drive("MOUT", level)
                t += HALF
        return fall + HALF

    async def receive(self, end):
        """None without an answer, False for a broken one, otherwise its 32 bits."""
        c = self.c
        start = await c.rise("SOUT", end + 105 * MS - c.now)
        if start is None:
            return None
        halves = []                                 # levels, up to the last edge
        level, last = 1, start
        while c.now < start + 45 * MS:
            # at most 2.3 ms lie between two edges, also around a bit without an edge in its middle
            t = await c.edge("SOUT", "any", 3 * MS)
            if t is None:
                if level:
                    continue
                break
            gap = t - last
            count = 1 if gap < 737 * US else 2 if gap < 1250 * US else max(3, round(gap / (510 * US)))
            halves += [level] * count
            level, last = 1 - level, t
        if level or len(halves) != 67:              # the 68th half is the low after the last fall
            return False
        halves.append(0)
        bits = []
        for first, second in zip(halves[::2], halves[1::2]):
            if first == second:
                return False
            bits.append(first)
        if not bits[0] or not bits[33] or sum(bits[1:33]) & 1:
            return False
        return int("".join(map(str, bits[1:33])), 2)

    async def do(self, command, *args):
        c = self.c
        kind, ident, value = {
            "status": lambda flags: (READ, 0, flags << 8),
            "control_setpoint": lambda v: (WRITE, 1, v),
            "boiler_temperature": lambda: (READ, 25, 0),
        }[command](*args)
        while self.last_fall is not None and c.now < self.last_fall + 101 * MS:     # 0.5 ms to the end, 100 ms pause, a margin
            await c.until(self.last_fall + 101 * MS)
        end = await self.send(request(kind, ident, value))
        answer = await self.receive(end)
        if answer is None:
            return "NO-ANSWER", None
        if answer is False or answer >> 16 & 0xFF != ident:
            return "BAD-ANSWER", None
        code = answer >> 28 & 7
        if code not in (4 + kind, 6, 7):
            return "BAD-ANSWER", None
        return NAMES[code], answer & 0xFFFF if code < 6 else None
