"""The reference with one mistake: needs 2 us after CE fell before it takes the next transfer."""


class Reference:
    def __init__(self, c):
        self.c = c
        c.release("IO")
        self.clock, self.ram = [0] * 9, [0] * 31
        self.turn = 0                           # counts orders for the IO pin: a later one cancels those that still wait
        self.new_transfer()

    def new_transfer(self):
        self.n, self.cmd, self.byte, self.got = 0, 0, 0, []
        self.mode = "command"                   # "command", "read", "write" or "ignore"
        self.answer, self.sent = [], 0

    async def main(self):
        c = self.c
        while True:
            name, _ = await c.edge(["CE", "SCLK"])
            if name == "CE":
                self.new_transfer()
                if c.level("CE"):
                    if c.now - getattr(self, "low", -1e9) < 2000:
                        self.mode = "ignore"
                else:
                    self.low = c.now
                    self.pin(None, c.rng.uniform(0, 69))
            elif c.level("CE"):
                if c.level("SCLK"):
                    if self.mode == "read":
                        self.pin(None, c.rng.uniform(0, 69))
                    else:
                        c.start(self.sample())
                elif self.mode == "read":
                    bit = self.answer[self.sent] if self.sent < len(self.answer) else 0
                    self.sent += 1
                    self.pin(bit, c.rng.uniform(0, 199))

    # the IO pin
    def pin(self, level, delay):
        self.turn += 1
        self.c.start(self.pin_later(level, delay, self.turn))

    async def pin_later(self, level, delay, turn):
        await self.c.delay(delay)
        if turn == self.turn:
            if level is None:
                self.c.release("IO")
            else:
                self.c.drive("IO", level)

    # bits from the controller
    async def sample(self):
        await self.c.delay(self.c.rng.uniform(0, 40))
        bit = self.c.level("IO")
        if self.mode == "command":
            self.cmd |= bit << self.n
            self.n += 1
            if self.n == 8:
                self.n = 0
                self.command()
        elif self.mode == "write":
            self.byte |= bit << self.n
            self.n += 1
            if self.n == 8:
                self.got.append(self.byte)
                self.n = self.byte = 0
                self.store()

    def command(self):
        ram, address = self.cmd >> 6 & 1, self.cmd >> 1 & 31
        if not self.cmd >> 7:
            self.mode = "ignore"
        elif self.cmd & 1:
            self.mode = "read"
            space = self.ram if ram else self.clock
            data = (self.ram if ram else self.clock[:8]) if address == 31 else space[address:address + 1]
            self.answer = [b >> i & 1 for b in data for i in range(8)]
        else:
            self.mode = "write"

    def store(self):
        ram, address, count = self.cmd >> 6 & 1, self.cmd >> 1 & 31, len(self.got)
        protected = self.clock[7] >> 7
        if address == 31 and ram:
            if count <= 31 and not protected:
                self.ram[count - 1] = self.got[-1]
        elif address == 31:
            if count == 8 and not protected:
                self.clock[:8] = self.got
        elif count == 1:
            if ram and address < 31 and not protected:
                self.ram[address] = self.got[0]
            elif not ram and address < 9 and (address == 7 or not protected):
                self.clock[address] = self.got[0]

    # the host
    async def do(self, command, *args):
        if command == "set_clock":
            self.clock = list(args[0])
        elif command == "set_ram":
            self.ram = list(args[0])
        elif command == "get_clock":
            return list(self.clock)
        elif command == "get_ram":
            return list(self.ram)
