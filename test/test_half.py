"""Pin edges on half clocks: a lane follows the fraction of its tick, or is always half a clock late."""

import os

import cocotb
from cocotb.triggers import ClockCycles, Edge
from cocotb.utils import get_sim_time

from braavos_host import reset, R
from braavos.bitasm import assemble

CLOCK = 16.668
# ns that real wires and gates (SDF_DELAYS=1), and a clock that is not high for half its period, may add to an edge
DELAYS = 0.4 * bool(os.environ.get("SDF_DELAYS")) + abs(float(os.environ.get("CLOCK_HIGH") or 50) - 50) / 100 * CLOCK
TOGGLE = ".wrap_target\n        out l0 0\n        out l0 1\n.wrap\n"


async def edges(dut, n):
    """Times (ns) of the next n changes of uo[0]."""
    got, last = [], int(dut.uo_out.value) & 1
    while len(got) < n:
        await Edge(dut.uo_out)
        v = int(dut.uo_out.value) & 1
        if v != last:
            got.append(get_sim_time("ns"))
            last = v
    return got


async def square(dut, div, frac, half, late=0):
    h = await reset(dut)
    await h.setup_engine(0, assemble(TOGGLE), div=div, lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.eng(0, R.E_DIV_FRAC), frac | half << 8 | late << 9)
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    await h.write(R.glob(R.G_CTRL), 1)
    await ClockCycles(dut.clk, 20)
    return await edges(dut, 600)


def spread(times, period):
    """Peak-to-peak distance (ns) from an even grid of `period`."""
    off = [t - i * period for i, t in enumerate(times)]
    return max(off) - min(off)


@cocotb.test()
@cocotb.parametrize(rate=[24.576e6, 22.5792e6, 7.3728e6])
async def test_jitter(dut, rate):
    """Audio and serial clocks that 60 MHz cannot divide: the edges get twice as even."""
    ticks = 1e9 / rate / CLOCK
    div, frac = int(ticks), round((ticks - int(ticks)) * 256)
    period = (div + frac / 256) * CLOCK
    whole, half = [spread(await square(dut, div, frac, x), period) for x in (0, 1)]
    dut._log.info(f"{rate / 1e6} MHz ticks: {whole:.2f} ns whole clocks, {half:.2f} ns half clocks")
    assert whole > 0.9 * CLOCK and half < 0.51 * CLOCK + DELAYS


@cocotb.test()
async def test_always_late(dut):
    """An engine lane set late moves by exactly half a clock and stays as even as it was."""
    on, late = [await square(dut, 5, 0, 0, x) for x in (0, 1)]
    phase = [t[0] % CLOCK for t in (on, late)]
    dut._log.info(f"phases {phase}")
    assert abs((phase[1] - phase[0]) % CLOCK - CLOCK / 2) < 0.01 + DELAYS
    assert spread(late, 5 * CLOCK) < 0.01 + DELAYS
