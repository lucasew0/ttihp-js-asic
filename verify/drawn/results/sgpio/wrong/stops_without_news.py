"""WRONG: the clock stops after 20 frames without a command.

An SGPIO (SFF-8485) controller for four drives in Python. Its timing is drawn anew for each run, from all that TASK.md allows."""


class Reference:
    OUT = ("SCLOCK", "SLOAD", "SDATAOUT")

    def __init__(self, c):
        self.c, r = c, c.rng
        for n in self.OUT:
            c.release(n)
        step = 25 / 3                                   # the wires move in steps of half a 60 MHz clock
        grid = lambda a, b: r.randrange(-int(-a // step), int(b // step) + 1) * step
        self.period = r.choice([10_000, grid(10_000, 10_500)])
        self.low = r.choice([4_700 + step, 5_000, grid(4_700, self.period - 4_400)])
        # SLOAD and SDATAOUT change so long after a falling edge of SCLOCK
        self.change = r.choice([self.low, self.low, grid(4_400, self.period - 200)])
        self.sample = r.choice([0, 0, r.uniform(0, 4_350)])   # SDATAIN is taken so long after the falling edge
        self.zeros = r.choice([5, r.randrange(5, 25)])
        self.contents, self.inputs = None, None

    async def main(self):
        pass

    def put(self, name, bit):
        self.c.release(name) if bit else self.c.drive(name, 0)

    async def do(self, command, *args):
        if command == "start":
            self.contents = (list(args[0]), args[1])
            self.c.start(self.run())
        elif command == "set_outputs":
            self.contents = (list(args[0]), args[1])
        elif command == "read_inputs":
            return self.inputs

    def frame(self):
        """The bits of SLOAD and SDATAOUT of the frame that begins now"""
        lamps, pattern = self.contents
        load = [pattern >> i & 1 for i in range(4)] + [0] * 7 + [1]
        data = [v >> i & 1 for v in lamps for i in range(3)]
        return load, data

    def clocks(self):
        """For every clock: the levels of SLOAD and SDATAOUT, and the number of the bit in its frame (None before the first)"""
        for i in range(self.zeros):
            yield 0, 0, None
        yield 1, 0, None
        while True:
            load, data = self.frame()
            self.count = self.count + 1 if getattr(self, 'seen', None) is self.contents else 0
            self.seen = self.contents
            if self.count > 20:
                while self.seen is self.contents:
                    yield None, None, None
            for i in range(12):
                yield load[i], data[i], i

    async def run(self):
        c = self.c
        clocks = self.clocks()
        load, data, i = next(clocks)
        self.put("SLOAD", load)
        self.put("SDATAOUT", data)
        await c.delay(5_000)
        t, got = c.now, []                              # t: the falling edge
        while True:
            self.put("SCLOCK", 0)
            await c.until(t + self.sample)
            bit = c.level("SDATAIN")
            if i is not None:
                got.append(bit)
                if i == 11:
                    self.inputs = [got[j] | got[j + 1] << 1 | got[j + 2] << 2 for j in (0, 3, 6, 9)]
                    got = []
            await self.between(t, clocks)
            load, data, i = self.now_out
            while load is None:
                t += self.period
                await c.until(t)
                load, data, i = self.now_out = next(clocks)
                if load is not None:
                    self.put('SLOAD', load)
                    self.put('SDATAOUT', data)
            t += self.period
            await c.until(t)

    async def between(self, t, clocks):
        """The rising edge of SCLOCK and the new levels, in the order of their times"""
        c = self.c
        for when, what in sorted([(t + self.low, "clock"), (t + self.change, "data")]):
            await c.until(when)
            if what == "clock":
                self.put("SCLOCK", 1)
            else:
                self.now_out = next(clocks)
                if self.now_out[0] is None:
                    return
                self.put("SLOAD", self.now_out[0])
                self.put("SDATAOUT", self.now_out[1])
