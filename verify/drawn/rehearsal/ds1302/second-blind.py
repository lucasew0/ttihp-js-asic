"""A DS1302 in Python, written from TASK.md and BENCH.md alone."""

BIT_AFTER = 150      # ns, falling edge of SCLK to the bit (the page: at most 200)
GO_AFTER = 40        # ns, rising edge of SCLK or fall of CE to letting go (the page: at most 70)


class Reference:
    def __init__(self, c):
        self.c = c
        c.release("IO")
        self.clock = [0] * 9
        self.ram = [0] * 31

    async def event(self, timeout=None):
        """The next edge of CE or SCLK as (name, level), or None after the timeout."""
        if timeout is None:
            got = await self.c.edge(["CE", "SCLK"], "any", 1e9)
        else:
            got = await self.c.edge(["CE", "SCLK"], "any", timeout)
        if got is None or got[0] is None or got[1] is None:
            return None
        return got[0], self.c.level(got[0])

    async def main(self):
        while True:
            e = await self.event()
            if e == ("CE", 1):
                await self.transfer()

    async def transfer(self):
        """From the rise of CE to its fall."""
        bits = []            # what came from the controller
        answer = None        # the bits still to send, for a read
        driving = False
        due = None           # when the next bit goes on the wire
        while True:
            e = await self.event(None if due is None else max(0.0, due - self.c.now))
            if e is None:
                if due is not None:
                    self.c.drive("IO", answer.pop(0))
                    driving, due = True, None
                continue
            name, level = e
            if name == "CE":
                if level == 0:
                    if driving:
                        await self.c.delay(GO_AFTER)
                        self.c.release("IO")
                    return
                continue
            if level == 1:
                due = None
                if answer is None:
                    bits.append(self.c.level("IO"))
                    if len(bits) >= 16 and len(bits) % 8 == 0:
                        self.store(bits)
                elif driving:
                    await self.c.delay(GO_AFTER)
                    self.c.release("IO")
                    driving = False
            else:
                if answer is None and len(bits) == 8 and bits[7] and bits[0]:
                    answer = self.contents(self.number(bits))
                if answer:
                    due = self.c.now + BIT_AFTER

    @staticmethod
    def number(bits):
        return sum(b << i for i, b in enumerate(bits))

    def contents(self, command):
        address = command >> 1 & 31
        if command & 0x40:
            data = self.ram if address == 31 else [self.ram[address]]
        elif address == 31:
            data = self.clock[:8]
        else:
            data = self.clock[address:address + 1]      # 9 to 30 don't occur: no answer
        return [b >> i & 1 for b in data for i in range(8)]

    def store(self, bits):
        """Called with every whole byte after the command."""
        command = self.number(bits[:8])
        if not command & 0x80 or command & 1:
            return
        n = len(bits) // 8 - 2                          # which data byte this is
        value = self.number(bits[-8:])
        address = command >> 1 & 31
        protected = self.clock[7] & 0x80
        if command == 0x8E:
            if n == 0:
                self.clock[7] = value
        elif protected:
            return
        elif command & 0x40:
            if address == 31:
                if n < 31:
                    self.ram[n] = value
            elif n == 0:
                self.ram[address] = value
        elif address == 31:
            if n == 7:
                self.clock[:8] = [self.number(bits[i:i + 8]) for i in range(8, 72, 8)]
        elif address < 9 and n == 0:
            self.clock[address] = value

    async def do(self, command, *args):
        if command == "set_clock":
            self.clock = list(args[0])
        elif command == "set_ram":
            self.ram = list(args[0])
        elif command == "get_clock":
            return list(self.clock)
        elif command == "get_ram":
            return list(self.ram)
