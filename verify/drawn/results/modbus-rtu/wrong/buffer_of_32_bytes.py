"""The reference with one mistake: has room for 32 bytes of a frame; the registers lie behind it in its memory"""

BIT = 1e9 / 19200


def crc16(data):
    r = 0xFFFF
    for b in data:
        r ^= b
        for _ in range(8):
            r = (r >> 1) ^ 0xA001 if r & 1 else r >> 1
    return r


class Reference:
    def __init__(self, c):
        self.c = c
        self.address, self.regs = None, [0] * 16
        c.release("BUS")
        rng = c.rng
        self.bit = BIT * rng.choice([0.9905, 1.0095, rng.uniform(0.991, 1.009), 1.0])       # its transmitter's clock
        self.silence = rng.uniform(950e3, 1950e3)                                           # that ends a frame, after the last stop bit
        self.pause = rng.choice([0, 0, 0, 850e3])                                           # longest between two of its characters
        self.push = rng.random() < 0.7                                                      # drives the ones, or leaves them to the pull-up
        self.hold = rng.choice([0, 499e3])

    async def main(self):
        while True:
            frame, end = await self.receive()
            answer = self.handle(frame) if frame is not None else None
            if answer is not None:
                await self.send(answer, end)

    async def receive(self):
        """Characters up to a silence: (bytes or None if one was bad, when the last stop bit ended)"""
        c, got, right = self.c, [], True
        t = await c.fall("BUS")
        while t is not None:
            bits = []
            for k in range(11):
                await c.until(t + (k + 0.5) * BIT)
                bits.append(c.level("BUS"))
            got.append(sum(b << i for i, b in enumerate(bits[1:9])))
            if 32 < len(got) <= 64:
                n, low = divmod(len(got) - 33, 2)
                self.regs[n] = self.regs[n] & 0xFF00 | got[-1] if low else got[-1] << 8 | self.regs[n] & 0xFF
            if sum(bits[1:10]) & 1:
                right = False
            if not bits[10]:
                right = False
            end = t + 11 * BIT
            t = await c.fall("BUS", end + self.silence - c.now)
        return (got if right else None), end

    def handle(self, frame):
        """The answer without CRC, or None"""
        if len(frame) < 4:
            return None
        if crc16(frame[:-2]) != frame[-2] | frame[-1] << 8:
            return None
        address, body = frame[0], frame[1:-2]
        if address not in (0, self.address):
            return None
        answer = self.carry_out(body)
        if address == 0:
            return None
        return [address] + answer

    def carry_out(self, body):
        fn = body[0]
        if fn not in (3, 6):
            return [fn | 0x80, 1]
        first, second = body[1] << 8 | body[2], body[3] << 8 | body[4]
        if fn == 3:
            if not 1 <= second <= 125:
                return [fn | 0x80, 3]
            if first + second > 16:
                return [fn | 0x80, 2]
            data = []
            for v in self.regs[first:first + second]:
                data += [v >> 8, v & 0xFF]
            return [fn, len(data)] + data
        if first > 15:
            return [fn | 0x80, 2]
        self.regs[first] = second
        return body

    async def send(self, answer, end):
        c = self.c
        check = crc16(answer)
        frame = answer + [check & 0xFF, check >> 8]
        t = end + c.rng.choice([2_005_300, 9_950e3, c.rng.uniform(2_005_300, 5e6)])
        for i, b in enumerate(frame):
            if i:
                t += c.rng.choice([0, self.pause])
            parity = bin(b).count("1") & 1
            for k, v in enumerate([0] + [b >> j & 1 for j in range(8)] + [parity, 1]):
                await c.until(t + k * self.bit)
                self.put(v)
            t += 11 * self.bit
        await c.until(t + self.hold)
        c.release("BUS")

    def put(self, v):
        if v and not self.push:
            self.c.release("BUS")
        else:
            self.c.drive("BUS", v)

    async def do(self, command, *args):
        if command == "set_address":
            self.address = args[0]
        elif command == "set_register":
            self.regs[args[0]] = args[1]
        elif command == "get_register":
            return self.regs[args[0]]
        else:
            raise ValueError(command)
