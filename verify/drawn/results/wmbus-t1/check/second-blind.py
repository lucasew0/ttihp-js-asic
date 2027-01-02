"""Second reference device (role: sender), written from TASK.md, BENCH.md and entry.json alone.
It uses the freedom the page gives: chip rate, preamble length, closing chips, delay and rest are drawn at random inside the limits."""

CODE = ["010110", "001101", "001110", "001011", "011100", "011001", "011010", "010011",
        "101100", "100101", "100110", "100011", "110100", "110001", "110010", "101001"]


def crc(block):
    reg = 0
    for byte in block:
        for i in range(7, -1, -1):
            top = (reg >> 15) ^ (byte >> i & 1)
            reg = (reg << 1) & 0xFFFF
            if top:
                reg ^= 0x3D65
    reg ^= 0xFFFF
    return bytes([reg >> 8, reg & 0xFF])


def telegram(maker, number, version, type_, data):
    m = 0
    for letter in maker:
        m = m * 32 + ord(letter) - 64
    digits = f"{number:08d}"
    serial = bytes(int(digits[i:i + 2], 16) for i in (6, 4, 2, 0))
    first = bytes([9 + len(data), 0x44, m & 0xFF, m >> 8]) + serial + bytes([version, type_])
    out = first + crc(first)
    for i in range(0, len(data), 16):
        out += data[i:i + 16] + crc(data[i:i + 16])
    return out


def chips(body, preamble, closing):
    return "01" * preamble + "0000111101" + "".join(CODE[b >> 4] + CODE[b & 15] for b in body) + "01" * closing


class Reference:
    def __init__(self, c):
        self.c = c
        self.queue = []
        self.running = False
        self.last_edge = None
        c.drive("CHIP", 1)

    async def main(self):
        pass

    async def do(self, command, *args):
        assert command == "send"
        maker, number, version, type_, data = args
        self.queue.append((self.c.now, telegram(maker, number, version, type_, bytes(data))))
        if not self.running:
            self.running = True
            self.c.start(self.work())

    async def work(self):
        c, rng = self.c, self.c.rng
        while self.queue:
            given, body = self.queue.pop(0)
            start = max(given, self.last_edge or 0) + rng.uniform(0, 4_500_000)
            if self.last_edge is not None:
                start = max(start, self.last_edge + 310_000)
            start = max(start, c.now)
            stream = chips(body, rng.randint(19, 40), rng.randint(1, 4))
            t = rng.uniform(9_110, 11_090)
            level = 1
            for i, chip in enumerate(stream):
                if int(chip) != level:
                    level = int(chip)
                    await c.until(start + i * t + rng.uniform(0, 200))
                    c.drive("CHIP", level)
                    self.last_edge = c.now
        self.running = False


if __name__ == "__main__":
    example = telegram("CEN", 12345678, 1, 7, bytes.fromhex("780B13436587"))
    print("crc check", crc(b"123456789").hex())
    print(example.hex(" "))
    print(chips(example, 0, 0))
