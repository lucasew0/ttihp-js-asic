"""The meter in Python, to test mytest.py. WRONG in the environment picks a mistake that the judge has to find; T, N, C, GAP stretch the limits."""
import os
WRONG = os.environ.get("WRONG", "")
T = float(os.environ.get("T", 10000))
PAIRS, CLOSING, GAP = int(os.environ.get("N", 19)), int(os.environ.get("C", 1)), float(os.environ.get("GAP", 301e3))
CODE = [0x16, 0x0D, 0x0E, 0x0B, 0x1C, 0x19, 0x1A, 0x13, 0x2C, 0x25, 0x26, 0x23, 0x34, 0x31, 0x32, 0x29]


def crc(b):
    r = 0
    for x in b:
        r ^= x << 8
        for _ in range(8):
            r = (r << 1 ^ (0x3D65 if r & 0x8000 else 0)) & 0xFFFF
    r ^= 0xFFFF if WRONG != "crc" else 0
    return bytes([r >> 8, r & 255] if WRONG != "crc order" else [r & 255, r >> 8])


class Reference:
    def __init__(self, c):
        self.c, self.queue, self.free = c, [], 0
        c.drive("CHIP", 1)

    async def main(self):
        c = self.c
        while True:
            while not self.queue:
                await c.delay(1000)
            s = self.queue.pop(0)
            t = max(c.now + 100, self.free)
            if WRONG == "late":
                t += 5.2e6
            for i, v in enumerate(s):
                await c.until(t + i * T + (700 if WRONG == "jitter" and i == 200 else 0) + (i * i * 0.03 if WRONG == "drift" else 0)
                              + (6000 if WRONG == "pause" and i > 300 else 0))
                c.drive("CHIP", int(v))
            self.free = t + (len(s) - 1) * T + GAP

    async def do(self, command, maker, number, version, kind, data):
        m = 0
        for x in maker:
            m = m * 32 + ord(x) - 64
        n = bytes.fromhex("%08d" % number)
        b = bytes([9 + len(data), 0x44]) + m.to_bytes(2, "little") + (n[::-1] if WRONG != "bcd" else n) + bytes([version, kind])
        out = b + crc(b)
        for i in range(0, len(data) + (WRONG == "empty block"), 16):
            out += data[i:i + 16] + crc(data[i:i + 16])
        s = "01" * PAIRS + "0000111101" + "".join(f"{CODE[x >> 4]:06b}{CODE[x & 15]:06b}" for x in out) + "01" * CLOSING
        self.queue.append(s)
        if WRONG == "twice":
            self.queue.append(s)
