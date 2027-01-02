"""Modbus RTU server with 16 holding registers: a reference device written from TASK.md alone."""

BIT = 1e9 / 19200
CHAR = 11 * BIT
FRAME_GAP = 1_450_000          # between 1.5 characters and 2.05 ms: the frame is over
ANSWER_AFTER = 2_100_000       # the answer begins this long after the end of the request


def crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def word(data, at):
    return data[at] << 8 | data[at + 1]


class Reference:
    def __init__(self, c):
        self.c = c
        self.address = None
        self.registers = [0] * 16
        c.release("BUS")

    async def main(self):
        while True:
            data, good, end = await self.receive()
            answer = self.carry_out(data) if good else None
            if answer is not None:
                await self.send(answer, end + ANSWER_AFTER)

    async def receive(self):
        """One frame, up to the silence after it: its bytes, whether every character was right, its end."""
        c = self.c
        data, good = [], True
        start = None
        while start is None:
            start = await c.fall("BUS", 1e9)
        while start is not None:
            bits = []
            for k in range(11):
                await c.until(start + (k + 0.5) * BIT)
                bits.append(c.level("BUS"))
            data.append(sum(bit << i for i, bit in enumerate(bits[1:9])))
            if bits[0] != 0 or sum(bits[1:10]) % 2 or bits[10] != 1:
                good = False
            end = start + CHAR
            start = await c.fall("BUS", end + FRAME_GAP - c.now)
        return data, good, end

    def carry_out(self, frame):
        """Does what the frame asks; gives the answer without CRC, or None."""
        if len(frame) < 4 or crc16(frame[:-2]) != frame[-2] | frame[-1] << 8:
            return None
        address, function, data = frame[0], frame[1], frame[2:-2]
        if address not in (0, self.address):
            return None
        answer = self.function(function, data)
        if address == 0:
            return None
        if isinstance(answer, int):
            return [address, function | 0x80, answer]
        return [address, function] + answer

    def function(self, function, data):
        """The data of the answer, or the code of an exception."""
        if function == 3 and len(data) == 4:
            first, count = word(data, 0), word(data, 2)
            if not 1 <= count <= 125:
                return 3
            if first + count > 16:
                return 2
            return [2 * count] + [b for v in self.registers[first:first + count] for b in (v >> 8, v & 255)]
        if function == 6 and len(data) == 4:
            number = word(data, 0)
            if number > 15:
                return 2
            self.registers[number] = word(data, 2)
            return list(data)
        if function in (3, 6):
            return 3                   # wrong length: the page says that this doesn't occur
        return 1

    async def send(self, answer, at):
        c = self.c
        crc = crc16(answer)
        for n, byte in enumerate(answer + [crc & 255, crc >> 8]):
            bits = [0] + [byte >> i & 1 for i in range(8)] + [bin(byte).count("1") & 1, 1]
            for k, bit in enumerate(bits):
                await c.until(at + (11 * n + k) * BIT)
                c.drive("BUS", bit)
        await c.until(at + 11 * (len(answer) + 2) * BIT)
        c.release("BUS")

    async def do(self, command, *args):
        if command == "set_address":
            self.address = args[0]
        elif command == "set_register":
            self.registers[args[0]] = args[1]
        elif command == "get_register":
            return self.registers[args[0]]
        else:
            raise ValueError(command)
