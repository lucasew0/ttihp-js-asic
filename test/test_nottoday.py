"""NOT TODAY (docs/not-today.md): a sensor forgets everything, or hangs with the data line low, in the middle of a transfer.
The computer sees a pause and nothing else. verify/nottoday breaks it at every moment and in more ways."""
import cocotb
from cocotb.triggers import ClockCycles, Lock

from braavos_host import reset, R
from nottoday import chips

CANARY = (0x1F, 0xA5)


class Sensor:
    """Registers that count up, on uio2 and uio3. Without its settings it measures zeros."""

    def __init__(self):
        self.reset()
        self.sick = None
        self.s = self.c = 1

    def reset(self):
        self.reg, self.ptr, self.low, self.state, self.bits = [0] * 128, 0, 0, None, []

    def value(self, i):
        return self.reg[i] if i < 0x3B else (self.reg[0x19] * 3 + self.reg[0x1B] + i) & 255 if self.reg[0x19] else 0

    def step(self, s, c, power):
        """the levels of both wires; sets self.low if the sensor pulls the data line"""
        if not power and not s and not c:
            self.sick = None
            self.reset()
        elif self.sick:
            self.low = power
        elif c and self.c and s != self.s:
            self.state, self.bits, self.low = (None if s else "address"), [], 0
        elif self.state and c and not self.c:
            self.bits.append(s)
        elif self.state and self.c and not c:
            n = len(self.bits)
            if n == 8 and self.state != "read":
                v = int("".join(map(str, self.bits)), 2)
                self.low, next_ = 1, self.state
                if self.state == "address":
                    next_ = {0xD0: "pointer", 0xD1: "read"}.get(v)
                    self.low = int(next_ is not None)
                elif self.state == "pointer":
                    self.ptr, next_ = v, "write"
                else:
                    self.reg[self.ptr], self.ptr = v, self.ptr + 1
                self.next = next_
            elif n == 9 or self.state == "read":
                if n == 9:
                    if self.state == "read":
                        self.next = None if self.bits[8] else "read"
                    self.state, self.bits, self.low, n = self.next, [], 0, 0
                    if self.state == "read":
                        self.out, self.ptr = self.value(self.ptr), self.ptr + 1
                if self.state == "read":
                    self.low = int(n < 8 and not self.out >> (7 - n) & 1)
        self.s, self.c = s, c


class Bench:
    def __init__(self, dut):
        self.dut, self.sensor, self.host_low, self.quiet, self.port = dut, Sensor(), 0, 0, Lock()

    async def start(self):
        self.h = await reset(self.dut)
        for addr, words in chips.image("combined", canary=CANARY, beat=200):
            await self.h.write(addr, words)
        cocotb.start_soon(self.wires())
        cocotb.start_soon(self.hurry())
        while not await self.read_chip(R.glob(R.MBOX_STAT)) & 0x80:
            await ClockCycles(self.dut.clk, 500)

    async def read_chip(self, addr):
        async with self.port:
            return await self.h.read(addr)

    async def wires(self):
        was = None
        while True:
            await ClockCycles(self.dut.clk, 6)
            pins = int(self.dut.uio_in.value)
            self.sensor.step(pins >> 2 & 1, pins >> 3 & 1, int(self.dut.uo_out.value) & 1)
            self.dut.uio_ext_low.value = self.host_low | self.sensor.low << 2
            self.quiet = self.quiet + 6 if pins == was else 0
            was = pins

    async def hurry(self):
        """The chip measures its pauses in rounds of its timer. While nothing moves, the round may as well be over."""
        while True:
            await ClockCycles(self.dut.clk, 500)
            if self.quiet > 1000:
                async with self.port:
                    await self.h.write(R.glob(R.TIMER), 0xFFF0)

    # ---- the computer
    async def drive(self, sda=None, scl=None, wait=75):
        for bit, v in ((1, sda), (2, scl)):
            if v is not None:
                self.host_low = self.host_low & ~bit | (0 if v else bit)
        self.dut.uio_ext_low.value = self.host_low | self.sensor.low << 2
        await ClockCycles(self.dut.clk, 4)
        while scl and not int(self.dut.uio_in.value) & 2:
            await ClockCycles(self.dut.clk, 10)
        await ClockCycles(self.dut.clk, wait)

    async def bit(self, v):
        await self.drive(sda=v, wait=40)
        await self.drive(scl=1)
        got = int(self.dut.uio_in.value) & 1
        await self.drive(scl=0, wait=30)
        return got

    async def begin(self):
        await self.drive(sda=1, wait=40)
        await self.drive(scl=1)
        await self.drive(sda=0)
        await self.drive(scl=0, wait=30)

    async def end(self):
        await self.drive(sda=0, wait=40)
        await self.drive(scl=1)
        await self.drive(sda=1, wait=150)

    async def send(self, *data):
        await self.begin()
        for v in data:
            for i in range(7, -1, -1):
                await self.bit(v >> i & 1)
            assert await self.bit(1) == 0, "not acknowledged"

    async def write(self, *data):
        await self.send(0xD0, *data)
        await self.end()

    async def read(self, reg, n, trouble=None):
        """trouble: (after so many bytes, what to do)"""
        await self.send(0xD0, reg)
        await self.send(0xD1)
        out = []
        for k in range(n):
            if trouble and trouble[0] == k:
                trouble[1]()
            v = 0
            for _ in range(8):
                v = v << 1 | await self.bit(1)
            await self.bit(int(k == n - 1))
            out.append(v)
        await self.end()
        return out


async def saves(b):
    return await b.read_chip(R.SRAM_BASE + chips.SAVES)


@cocotb.test()
async def test_sensor_forgets_and_hangs(dut):
    b = Bench(dut)
    await b.start()
    await b.write(0x19, 7)
    await b.write(0x1B, 0x18, 0x10)
    want = [(7 * 3 + 0x18 + i) & 255 for i in range(0x3B, 0x41)]
    assert await b.read(0x3B, 6) == want and await saves(b) == 0
    # a dip of the supply between two bytes
    assert await b.read(0x3B, 6, (3, b.sensor.reset)) == want
    n = await saves(b)
    # it hangs and pulls the data line low
    b.sensor.sick = True
    assert await b.read(0x3B, 6) == want and await saves(b) == n + 1
    # in the middle of a write
    await b.send(0xD0, 0x1A)
    b.sensor.sick = True
    for i in range(7, -1, -1):
        await b.bit(3 >> i & 1)
    assert await b.bit(1) == 0
    await b.end()
    assert await saves(b) == n + 2 and b.sensor.reg[0x19:0x1D] == [7, 3, 0x18, 0x10] and b.sensor.reg[CANARY[0]] == CANARY[1]
