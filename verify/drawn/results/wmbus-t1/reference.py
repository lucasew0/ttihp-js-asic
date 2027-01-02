"""A correct sender of Wireless M-Bus mode T1 telegrams. Where TASK.md leaves a range (chip rate, drift, jitter, length of the preamble and of
the closing chips, when send is done), it draws from the whole range, to test that the judge allows it."""
import math

WORDS = ["010110", "001101", "001110", "001011", "011100", "011001", "011010", "010011",
         "101100", "100101", "100110", "100011", "110100", "110001", "110010", "101001"]


def check_word(block):
    c = 0x0000
    for byte in block:
        for i in range(7, -1, -1):
            top = c >> 15 ^ byte >> i & 1
            c = c << 1 & 0xFFFF
            if top:
                c ^= 0x3D65
    c ^= 0xFFFF
    return [c >> 8, c & 0xFF]


def telegram(maker, number, version, kind, data):
    a, b, c = (ord(x) - 64 for x in maker)
    m = a << 10 | b << 5 | c
    bcd = int(str(number), 16)
    serial = [bcd >> s & 0xFF for s in (0, 8, 16, 24)]
    out = [9 + len(data), 0x44, m & 0xFF, m >> 8] + serial + [version, kind]
    out += check_word(out)
    for i in range(0, len(data), 16):
        block = list(data[i:i + 16])
        out += block + check_word(block)
    return out


def encode(byte):
    return WORDS[byte >> 4] + WORDS[byte & 15]


class Reference:
    def __init__(self, c):
        self.c = c
        self.queue, self.sent, self.free = [], 0, 0
        self.taken = 0
        c.drive("CHIP", 1)

    async def do(self, command, *args):
        self.queue.append(args)
        self.taken += 1
        mine = self.taken
        if self.c.rng.random() < 0.5:                       # done at once, or when the telegram is out
            while self.sent < mine:
                await self.c.delay(20_000)

    async def main(self):
        c = self.c
        while True:
            while not self.queue:
                await c.delay(5_000)
            args = self.queue.pop(0)
            await c.until(self.free + 301_000)
            chips = "01" * c.rng.choice([19, 20, 24, 40]) + "0000111101"
            chips += "".join(encode(byte) for byte in telegram(*args))
            chips += "01" * c.rng.randint(1, 4)
            await self.send(chips)
            self.free = c.now
            self.sent += 1

    async def send(self, chips):
        c = self.c
        chip = c.rng.choice([10_000, 9_100, 11_100, c.rng.uniform(9_100, 11_100)])
        wave, phase = c.rng.uniform(0, 0.007), c.rng.uniform(0, 6.28)
        t = c.now + 1_000
        for i, x in enumerate(chips):
            await c.until(t + c.rng.uniform(-200, 200))
            c.drive("CHIP", int(x))
            if i == len(chips) - 1:
                break
            # the rate swings by up to 0.7 %; the mean over the telegram stays within the limits
            t += min(max(chip * (1 + wave * math.sin(phase + i / 40)), 9_095), 11_105)
