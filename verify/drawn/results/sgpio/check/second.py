"""SGPIO controller for four drives, written from TASK.md alone (a reference device for bench.py --reference).

Where the page allows a range (period, duty, lead of SLOAD, number of clocks before the first frame) a value is drawn for
every run, so that the judge sees more than one right device."""


class Reference:
    def __init__(self, c):
        self.c = c
        for name in ("SCLOCK", "SLOAD", "SDATAOUT"):
            c.release(name)
        self.contents = None          # (lamps, pattern) for the next frame that begins
        self.inputs = None            # the last complete frame

    async def main(self):
        pass                          # nothing moves before `start`

    async def do(self, command, *args):
        if command == "start":
            self.contents = (list(args[0]), args[1])
            self.c.start(self.bus())
            return None
        if command == "set_outputs":
            self.contents = (list(args[0]), args[1])
            return None
        if command == "read_inputs":
            return None if self.inputs is None else list(self.inputs)
        raise ValueError(command)

    def put(self, name, bit):
        """Open drain: pull low for a 0, let go for a 1."""
        if bit:
            self.c.release(name)
        else:
            self.c.drive(name, 0)

    async def bus(self):
        c = self.c
        low = c.rng.uniform(4_900, 5_200)
        high = c.rng.uniform(10_050, 10_450) - low
        zeros = c.rng.randint(5, 24)
        c.drive("SLOAD", 0)
        t = c.now + c.rng.uniform(300, 20_000)       # the first falling edge
        await c.until(t)
        c.drive("SCLOCK", 0)

        async def clock(sload, sdataout):
            """Rising edge with new data, then the falling edge; gives SDATAIN as it is there."""
            nonlocal t
            t += low
            await c.until(t)
            c.release("SCLOCK")
            self.put("SLOAD", sload)
            self.put("SDATAOUT", sdataout)
            t += high
            await c.until(t)
            bit = c.level("SDATAIN")
            c.drive("SCLOCK", 0)
            return bit

        for _ in range(zeros - 1):                   # the first of the zeros was the falling edge from rest
            await clock(0, 1)
        await clock(1, 1)
        while True:
            # The contents are taken when the frame begins: at the rising edge of its clock 0.
            await c.until(t + low)
            lamps, pattern = self.contents
            got = [0, 0, 0, 0]
            for n in range(12):
                sload = pattern >> n & 1 if n < 4 else n == 11
                got[n // 3] |= await clock(sload, lamps[n // 3] >> n % 3 & 1) << n % 3
            self.inputs = got                        # complete with the falling edge of clock 11
