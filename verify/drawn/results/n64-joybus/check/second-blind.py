"""A second, independent N64 controller, written from TASK.md alone."""

US = 1000.0
THRESHOLD = 2 * US      # a low shorter than this is a 1, a longer one a 0
REST = 50 * US          # high for longer than this: whatever came before is over
TURNAROUND = 2 * US     # from the rising edge of the console's stop bit to our first falling edge


class Reference:
    def __init__(self, c):
        self.c = c
        self.state = bytes(4)
        c.release("DATA")

    async def main(self):
        c = self.c
        bits = []
        while True:
            fell = await c.fall("DATA", REST)
            if fell is None:            # at rest: forget an incomplete message
                bits = []
                continue
            rose = await c.rise("DATA", None)
            if len(bits) < 8:
                bits.append(1 if rose - fell < THRESHOLD else 0)
                continue
            # the ninth low pulse is the stop bit: the message is complete
            command = 0
            for bit in bits:
                command = command << 1 | bit
            bits = []
            answer = self.answer(command)
            if answer is not None:
                await c.until(rose + TURNAROUND)
                await self.send(answer)

    def answer(self, command):
        if command in (0x00, 0xFF):
            return bytes([0x05, 0x00, 0x02])
        if command == 0x01:
            return self.state
        return None

    async def send(self, data):
        c = self.c
        t = c.now
        for byte in data:
            for i in range(7, -1, -1):
                low = 1 * US if byte >> i & 1 else 3 * US
                c.drive("DATA", 0)
                await c.until(t + low)
                c.release("DATA")
                t += 4 * US
                await c.until(t)
        c.drive("DATA", 0)
        await c.until(t + 2 * US)
        c.release("DATA")

    async def do(self, command, *args):
        if command == "set_state":
            buttons, x, y = args
            self.state = bytes([buttons >> 8 & 0xFF, buttons & 0xFF, x & 0xFF, y & 0xFF])
            return None
        raise ValueError(command)
