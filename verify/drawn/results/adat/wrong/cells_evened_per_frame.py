"""WRONG: cells of 83.33 ns, and the sync is shortened so that the frame has the right length. Otherwise as reference.py."""

CELL = 1e9 / (256 * 48_000)
STEP = 25 / 3                       # the chip moves a wire only in steps of 8.33 ns


class Reference:
    def __init__(self, c):
        self.c = c
        self.user, self.table, self.started, self.begin = 0, [[0] * 8], False, 0.0
        c.drive("OPT", 0)
        kind = c.rng.randrange(3)
        self.stepped = kind == 0                                            # like the chip: each edge on the next step of its clock
        self.cell = CELL * (1 + (0 if kind == 0 else c.rng.choice([-950, 950, c.rng.uniform(-950, 950)])) * 1e-6)
        self.jitter = 11.8 if kind == 1 else 0

    def frame(self, row):
        """The bits of a frame in the order of transmission"""
        bits = [0] * 10 + [1]
        bits += [self.user >> i & 1 for i in (3, 2, 1, 0)]
        bits += [1]
        for sample in row:
            for i in range(23, -1, -1):
                bits.append(sample >> i & 1)
                if i % 4 == 0:
                    bits.append(1)
        return bits

    def moment(self, n):
        """When the edge at the beginning of bit cell n is due"""
        k = n % 256
        t = self.begin + (n - k + 256) * self.cell - (256 - k) * 10 * STEP
        if self.stepped:
            return round(t / STEP) * STEP
        return t + self.c.rng.uniform(-self.jitter, self.jitter)

    async def main(self):
        c = self.c
        while not self.started:
            await c.delay(1000)
        self.begin = c.now + c.rng.uniform(100, 150e3)
        n, level, f = 0, 0, 0
        while True:
            for bit in self.frame(self.table[f % len(self.table)]):
                if bit:
                    await c.until(self.moment(n))
                    level ^= 1
                    c.drive("OPT", level)
                n += 1
            f += 1

    async def do(self, command, *args):
        if command == "set_user":
            self.user = args[0]
        elif command == "set_table":
            self.table = [list(row) for row in args[0]]
        elif command == "start":
            self.started = True
        else:
            raise ValueError(command)
