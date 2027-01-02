"""WRONG: only the high part is measured, and 5 ticks are added"""

TABLE = [0, 13, 7, 10, 14, 3, 9, 4, 1, 12, 6, 11, 15, 2, 8, 5]
CAL_SHORTEST, CAL_LONGEST = 128e3, 206e3        # ns: a pulse between these is a calibration pulse
WAITING = 16


def crc(nibbles):
    c = 5
    for n in nibbles + [0]:
        c = TABLE[c] ^ n
    return c


class Reference:
    def __init__(self, c):
        self.c = c
        c.release("SENT")
        self.queue = []                         # good messages that the host has not fetched
        self.before = None                      # length of the calibration pulse before
        self.tick = None                        # of the message under way; None: waiting for a calibration pulse
        self.nibbles = []
        self.same = True                        # the calibration pulse was like the one before

    async def main(self):
        last = await self.c.fall("SENT")
        while True:
            up = await self.c.rise("SENT")
            now = await self.c.fall("SENT")
            last = now - (now - up) * (56 / 51 if now - up > 115e3 else 1) - (0 if now - up > 115e3 else 5 * (self.tick or 3000))
            self.pulse(now - last)
            last = now

    def pulse(self, ns):
        if CAL_SHORTEST <= ns <= CAL_LONGEST:
            self.same = self.before is None or abs(ns - self.before) <= self.before / 64
            self.before = ns
            self.tick = ns / 56
            self.nibbles = []
            return
        if self.tick is None:
            return
        n = round(ns / self.tick) - 12
        if not 0 <= n <= 15:
            self.tick = None
            return
        self.nibbles.append(n)
        if len(self.nibbles) == 8:
            self.tick = None
            self.message(self.nibbles)

    def message(self, n):
        if crc(n[1:7]) == n[7] and self.same:
            self.report((n[0], n[1] << 8 | n[2] << 4 | n[3], n[6] << 8 | n[5] << 4 | n[4]))

    def report(self, m):
        if len(self.queue) < WAITING:
            self.queue.append(m)

    async def do(self, command, *args):
        if command != "get_message":
            raise ValueError(command)
        return self.queue.pop(0) if self.queue else None
