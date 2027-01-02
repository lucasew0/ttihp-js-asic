"""ADAT Lightpipe sender, written from TASK.md alone (then the order of the user bits followed the repaired page)."""

T = 1e9 / 12_288_000


def sample_bits(value):
    bits = []
    for shift in range(20, -1, -4):
        nibble = value >> shift & 15
        bits += [nibble >> 3 & 1, nibble >> 2 & 1, nibble >> 1 & 1, nibble & 1, 1]
    return bits


def frame_bits(user, row):
    bits = [0] * 10 + [1] + [user >> i & 1 for i in (3, 2, 1, 0)] + [1]
    for sample in row:
        bits += sample_bits(sample)
    assert len(bits) == 256
    return bits


class Reference:
    def __init__(self, c):
        self.c = c
        self.user = None
        self.table = None
        self.begin = None
        c.drive("OPT", 0)

    async def main(self):
        while self.begin is None:
            await self.c.delay(1_000)
        level = 0
        cell = 0
        row = 0
        while True:
            for bit in frame_bits(self.user, self.table[row]):
                if bit:
                    await self.c.until(self.begin + cell * T)
                    level ^= 1
                    self.c.drive("OPT", level)
                cell += 1
            row = (row + 1) % len(self.table)

    async def do(self, command, *args):
        if command == "set_user":
            self.user = args[0]
        elif command == "set_table":
            self.table = [list(row) for row in args[0]]
        elif command == "start":
            self.begin = self.c.now + 20_000
        else:
            raise ValueError(command)
