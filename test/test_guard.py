"""Guards: a pin that makes lanes let go of their wires, whatever the program does."""
import random

import cocotb
from cocotb.simtime import get_sim_time
from cocotb.triggers import ClockCycles, Timer, ValueChange

from braavos_host import reset, R
from braavos.bitasm import assemble

GUARD = 0xB4                                    # + engine: [4:0] pin, [5] level, [6] on, [7] stay, [8] restart, [15:12] lanes
DRIVE = "set l0=0\nh: jmp h"                     # a program that never lets go


async def driving(dut, e=1):
    h = await reset(dut)
    h.set_input(0, 0)
    await h.setup_engine(e, assemble(DRIVE), div=1, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + 2, R.pinsel(e, 0))
    await h.write(R.glob(R.G_PINSEL) + 3, R.pinsel(e, 1))
    await h.write(R.glob(R.G_CTRL), 1 << e)
    await ClockCycles(dut.clk, 20)
    assert int(dut.uio_oe.value) >> 2 & 3 == 3
    return h


@cocotb.test()
async def test_lets_go_in_time(dut):
    """At any moment of the clock: 1.5 to 2.5 clocks from pin to pin, both ways, and only the chosen lane."""
    h = await driving(dut)
    await h.write(R.glob(GUARD + 1), R.ui(0) | 1 << 5 | 1 << 6 | 1 << 12)
    rng, took = random.Random(5), []
    for k in range(200):
        await Timer(rng.randint(200_000, 260_000), unit="ps")
        t = get_sim_time("ps")
        h.set_input(0, 1 - k % 2)
        await ValueChange(dut.uio_oe)
        took.append((get_sim_time("ps") - t) / 1000)
        assert int(dut.uio_oe.value) >> 2 & 3 == (2 if k % 2 == 0 else 3)
    dut._log.info("release after %.1f to %.1f ns", min(took), max(took))
    assert 24.9 < min(took) and max(took) < 42


@cocotb.test()
async def test_stays_and_restarts(dut):
    """[7]: a short pulse is enough and only a write ends it. [8]: the running program starts again, a halted one does not."""
    h = await driving(dut)
    g = R.glob(GUARD + 1)
    await h.write(g, R.ui(0) | 1 << 5 | 1 << 6 | 1 << 7 | 3 << 12)
    h.set_input(0, 1)
    await ClockCycles(dut.clk, 2)
    h.set_input(0, 0)
    await ClockCycles(dut.clk, 30)
    assert int(dut.uio_oe.value) >> 2 & 3 == 0
    assert await h.read(g) >> 9 & 1 == 1
    await h.write(g, 0)
    await ClockCycles(dut.clk, 5)
    assert int(dut.uio_oe.value) >> 2 & 3 == 3 and await h.read(g) == 0
    await h.setup_engine(1, assemble("ld x 3\na: jmp x-- a\nh: jmp h"), div=1, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
    await h.write(g, R.ui(0) | 1 << 5 | 1 << 6 | 1 << 8)
    pc = dut.user_project.e_pc[1]
    assert int(pc.value) == 2
    h.set_input(0, 1)
    seen = set()
    for _ in range(12):
        await ClockCycles(dut.clk, 1)
        seen.add(int(pc.value))
    assert seen == {0, 1, 2} and int(pc.value) == 2
    h.set_input(0, 0)
    await ClockCycles(dut.clk, 10)
    await h.write(R.glob(R.G_CTRL), 1 << 5)      # halted
    h.set_input(0, 1)
    await ClockCycles(dut.clk, 20)
    assert await h.read(R.glob(R.G_CTRL)) & 2 == 0
