"""SPI target, receiving: look at the data after the edge that changes it, not after the edge that announces it.

    cd test; PYTHONPATH=../verify/fastspi COCOTB_TEST_MODULES=fast_spi make

The usual program waits for the edge on which the data is taken and reads the line one clock later. By then up to two clocks have
gone by, and on a fast bus the next bit is already there. The data changes on the other edge and stands for a whole period from
there, so a program that waits for that one has twice the time. In modes 0 and 2 the first bit has no such edge; chip select stands in for it.
The controller's data has to stand one clock (16.7 ns) after its edge; for a slower one add a delay to the `wait`."""

import random

import cocotb
from cocotb.triggers import ClockCycles, Timer

from braavos_host import R, reset  # first: it knows where the assembler is
from braavos.bitasm import assemble

WORDS = 4


def usual(mode):
    return f".wrap_target\nwait {'rise' if mode in (0, 3) else 'fall'} l1\nin l0\n.wrap"


def early(mode):
    first = "" if mode & 1 else "wait fall l2\nin l0\n"
    return first + f".wrap_target\nwait {'fall' if mode in (0, 3) else 'rise'} l1\nin l0\n.wrap"


async def controller(h, mode, bits, period, duty, late):
    """period and late in ps; `late`: how long after the edge its data changes"""
    idle, data = mode >> 1, 0

    def pins(d, c, s=0):
        for i, v in enumerate((d, c, s)):
            h.set_input(i, v)
    if not mode & 1:
        data = bits[0]
    pins(data, idle)
    await Timer(period // 2, "ps")
    high = int(period * duty)
    for k in range(len(bits)):
        for clock, length in ((1 - idle, high), (idle, period - high)):
            pins(data, clock)
            if (clock != idle) == bool(mode & 1):                    # this edge changes the data
                await Timer(late, "ps")
                data = (bits + [0])[k if mode & 1 else k + 1]
                pins(data, clock)
                length -= late
            await Timer(length, "ps")


async def works(dut, mode, program, period_ns, seed):
    rng, h = random.Random(seed), await reset(dut)
    h.set_input(0, 0)
    h.set_input(1, mode >> 1)
    h.set_input(2, 1)
    await h.setup_engine(0, assemble(program), 1, shift=R.shift_cfg(rx_bits=16, autopull=False),
                         lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2)))
    await h.write(R.glob(R.G_CTRL), 1)
    await ClockCycles(dut.clk, 20)
    await Timer(rng.randint(1, 16000), "ps")
    bits = [rng.getrandbits(1) for _ in range(16 * WORDS)]
    await controller(h, mode, bits, period_ns * 1000, rng.uniform(.45, .55), rng.randint(1, 6000))
    await ClockCycles(dut.clk, 30)
    got = [await h.read(R.eng(0, R.E_RXFIFO)) for _ in range(WORDS)]
    return [w >> i & 1 for w in got for i in range(16)] == bits


@cocotb.test()
@cocotb.parametrize(mode=[0, 1, 2, 3])
async def test_fast_receive(dut, mode):
    for period in (400, 100, 38):
        for seed in range(6):
            assert await works(dut, mode, early(mode), period, seed), (period, seed)
    assert not all([await works(dut, mode, usual(mode), 38, seed) for seed in range(6)])      # control
