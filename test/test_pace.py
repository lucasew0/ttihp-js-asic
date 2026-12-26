"""An engine that takes its ticks from an outside clock (SSCFG bits 5:4), as an SPI target in mode 0."""

import random

import cocotb
from cocotb.triggers import ClockCycles

from braavos_host import reset, R
from braavos.bitasm import assemble
from wire import now, until

SCK, MOSI, CS = 0, 1, 2           # ui pins

TARGET = """
        wait txavail            ; an OUT that finds no word uses up its tick
        wait low l2 resync      ; one tick without an edge, for the first bit
        out l3 tsr
.wrap_target
        in l1                   ; at each rise
        out l3 tsr              ; at each fall
.wrap
"""


async def frame(dut, h, mhz, words, rng, jitter=1.0):
    """One frame of [(there, back)]; every edge is up to `jitter` ns off. Returns (at the chip, at the controller)."""
    half = 500 / mhz
    await h.write(R.glob(R.G_CTRL), 0)
    h.set_input(CS, 1)
    h.set_input(SCK, 0)
    await h.setup_engine(0, assemble(TARGET), div=1, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False),
                         lanecfg=R.lane_cfg({3: {"oe"}}), lanein0=R.lane_in(R.ui(SCK), R.ui(MOSI)),
                         lanein1=R.lane_in(R.ui(CS)), sscfg=R.SS_PACE_BOTH)
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 3))
    await h.write(R.glob(R.G_CTRL), 1)
    for _, back in words:
        await h.write(R.eng(0, R.E_TXFIFO), back)
    t = now() + 200 + rng.random() * 17
    await until(t)
    h.set_input(CS, 0)
    t += 200
    wobble = lambda: rng.uniform(-jitter, jitter)
    got = []
    for there, _ in words:
        v = 0
        for i in range(7, -1, -1):
            await until(t + wobble())
            h.set_input(SCK, 0)
            h.set_input(MOSI, there >> i & 1)
            await until(t + half + wobble())
            v = v << 1 | int(str(dut.uo_out.value)[-1] == "1")
            h.set_input(SCK, 1)
            t += 2 * half
        got.append(v)
    await until(t)
    h.set_input(SCK, 0)
    await ClockCycles(dut.clk, 20)
    seen = [await h.read(R.eng(0, R.E_RXFIFO)) for _ in words]
    await h.write(R.eng(0, R.E_CTRL), 0)
    return seen, got


def words(rng):
    return [(rng.getrandbits(8), rng.getrandbits(8)) for _ in range(4)]


@cocotb.test()
@cocotb.parametrize(mhz=[1, 7])
async def test_pace_both_ways(dut, mhz):
    """Every bit right in both directions."""
    h, rng = await reset(dut), random.Random(mhz)
    for _ in range(6):
        w = words(rng)
        assert await frame(dut, h, mhz, w, rng) == ([a for a, _ in w], [b for _, b in w])


@cocotb.test()
async def test_pace_receive_fast(dut):
    """22 MHz into a 60 MHz chip: what arrives is right (replies are too late at this speed)."""
    h, rng = await reset(dut), random.Random(22)
    for _ in range(10):
        w = words(rng)
        seen, _ = await frame(dut, h, 22, w, rng)
        assert seen == [a for a, _ in w]
