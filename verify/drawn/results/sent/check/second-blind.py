"""SENT receiver, written from TASK.md alone."""

T = [0, 13, 7, 10, 14, 3, 9, 4, 1, 12, 6, 11, 15, 2, 8, 5]

CAL_MIN, CAL_MAX = 128_000.0, 206_000.0        # ns, in the middle of the gaps that aren't sent


def crc(nibbles):
    c = 5
    for n in list(nibbles) + [0]:
        c = T[c] ^ n
    return c


class Reference:
    def __init__(self, c):
        self.c = c
        c.release("SENT")
        self.queue = []
        self.previous = None        # the last pulse with the length of a calibration pulse
        self.tick = None            # None: no message under way, a calibration pulse is due
        self.trusted = False        # rule 4 for the message under way
        self.nibbles = []

    def pulse(self, length):
        if CAL_MIN <= length <= CAL_MAX:
            before, self.previous = self.previous, length
            self.trusted = before is None or abs(length - before) * 64 <= before
            self.tick = length / 56
            self.nibbles = []
            return
        if self.tick is None:
            return
        n = int(length / self.tick + 0.5) - 12
        if not 0 <= n <= 15:
            self.tick = None
            return
        self.nibbles.append(n)
        if len(self.nibbles) < 8:
            return
        self.tick = None
        status, a, b, c, d, e, f, check = self.nibbles
        if self.trusted and check == crc((a, b, c, d, e, f)):
            self.queue.append((status, a << 8 | b << 4 | c, f << 8 | e << 4 | d))

    async def main(self):
        last = None
        while True:
            t = await self.c.fall("SENT", 1e9)
            if t is None:
                continue
            if last is not None:
                self.pulse(t - last)
            last = t

    async def do(self, command, *args):
        if command != "get_message":
            raise ValueError(command)
        return self.queue.pop(0) if self.queue else None
