"""What the computer has to see: a device that never fails, written down from its description, not from the bench."""
M32 = 0xFFFFFFFF


def mix(x):
    x ^= x >> 16
    x = x * 0x7FEB352D & M32
    x ^= x >> 15
    x = x * 0x846CA68B & M32
    return x ^ x >> 16


def hash2(a, b):
    return mix(mix((a + 0x9E3779B9) & M32) ^ (b * 0x01000193 & M32))


class Registers:
    """128 registers that count up: 0-3F settings, 40-7F measurements that depend on every setting."""

    def __init__(self, seed, addr=0x68, reset=None):
        self.seed, self.addr, self.reset, self.ptr = seed, addr, reset, 0
        self.clear()

    def clear(self):
        self.reg = [hash2(self.seed, i) >> 3 & 0xFF for i in range(64)]
        self.ptr = 0

    def write(self, data):
        if data:
            self.ptr = data[0] & 127
        for v in data[1:]:
            if self.ptr < 64:
                self.reg[self.ptr] = v
            if (self.ptr, v) == self.reset:
                self.clear()
                self.planted()
                continue
            self.ptr = self.ptr + 1 & 127

    def planted(self):
        pass

    def look(self, i):
        if i < 64:
            return self.reg[i]
        h = self.seed
        for r in self.reg:
            h = hash2(h, r)
        return hash2(h, i) & 0xFF

    def read(self, n):
        out = []
        for _ in range(n):
            out.append(self.look(self.ptr))
            self.ptr = self.ptr + 1 & 127
        return out

    def state(self):
        return "".join("%02x" % r for r in self.reg)


class Banks(Registers):
    """Order matters: 0 picks a bank, 1 opens the lock with 5A, 2-F are settings of the bank and only count while open.
    70-7F are outside the banks."""

    def clear(self):
        self.reg = [hash2(self.seed, i) >> 3 & 0xFF for i in range(256)]
        self.bank, self.open, self.ptr = 0, False, 0

    def write(self, data):
        if data:
            self.ptr = data[0] & 127
        for v in data[1:]:
            if self.ptr == 0:
                self.bank = v & 7
            elif self.ptr == 1:
                self.open = v == 0x5A
            elif self.ptr >= 0x70:
                self.reg[128 + self.ptr] = v
            elif self.ptr < 16 and self.open:
                self.reg[self.bank * 16 + self.ptr] = v
            self.ptr = self.ptr + 1 & 127

    def look(self, i):
        if i >= 0x70:
            return self.reg[128 + i]
        return self.bank if i == 0 else int(self.open) if i == 1 else self.reg[self.bank * 16 + i] if i < 16 else hash2(self.seed, i) & 0xFF

    def state(self):
        return "".join("%02x" % r for i, r in enumerate(self.reg[:128]) if i % 16 > 1)


class Motion(Registers):
    """Like a common motion sensor: asleep after a reset (6B = 40), and asleep it measures nothing but zeros."""

    def clear(self):
        self.reg = [0] * 128
        self.reg[0x6B], self.reg[0x75], self.ptr = 0x40, 0x68, 0

    def write(self, data):
        if data:
            self.ptr = data[0] & 127
        for v in data[1:]:
            if not 0x3B <= self.ptr <= 0x48 and self.ptr != 0x75:
                self.reg[self.ptr] = v
            if (self.ptr, v) == self.reset:
                self.clear()
                self.planted()
                continue
            self.ptr = self.ptr + 1 & 127

    def look(self, i):
        r = self.reg
        if not 0x3B <= i <= 0x48:
            return r[i]
        if r[0x6B] & 0x40:
            return 0
        return hash2(hash2(hash2(hash2(self.seed, r[0x19]), r[0x1A]), r[0x1B]), r[0x1C] * 256 + i) & 0xFF

    def state(self):
        return "".join("%02x" % r for r in self.reg[:0x70])


def transcript(dev, script, limit=None):
    """limit: the device takes only so many bytes of a write after the address"""
    log, i = "", 0
    while i < len(script):
        t = script[i]
        i += 1
        if t[0] == "p":
            continue
        if t[0] == ".":
            log += "."
            continue
        log += t[0]
        refused = t[1] != dev.addr
        log += "!" if refused else "+"
        if not refused and t[0] == "w":
            n = len(t[2]) if limit is None else min(limit, len(t[2]))
            dev.write(t[2][:n])
            log += "+" * n
            if n < len(t[2]):
                log += "!"
                refused = True
        elif not refused:
            log += "".join("%02x" % v for v in dev.read(t[2]))
        if refused:
            log += "."
            while i < len(script) and script[i][0] != ".":
                i += 1
            i += 1
    return log, dev.state()
