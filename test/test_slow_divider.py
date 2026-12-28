"""The slowest divider settings: each is either refused by check_divider or makes no tick that is too short."""
import cocotb
from cocotb.simtime import get_sim_time
from cocotb.triggers import ClockCycles, FallingEdge, Timer, ValueChange

from braavos_host import reset, R
from braavos.bitasm import assemble

TOGGLE = "set l0=0\nset l0=1"       # the pin changes at every tick
PERIOD = 16.668

# divider, fraction, HALF_IN, half mode, the input edge near the second tick, refused
CASES = [
    (65535, 0, False, False, None, False),
    (65535, 128, False, False, None, True),
    (65534, 255, False, False, None, False),
    (43690, 128, False, True, "on the tick", False),
    (43690, 128, True, True, "on the tick", True),
    (32766, 128, True, False, "on the tick", False),
    (32768, 128, True, False, "on the tick", True),
    (65535, 0, True, False, "before the tick", True),
    # out of range: a write cuts them to 16 bits, which gives 65535, 65535, 32767 and 43691
    (-1, 128, False, False, None, True),
    (131071, 128, False, False, None, True),
    (-32769, 192, True, False, "on the tick", True),
    (-21845, 128, False, True, "on the tick", True),
]


@cocotb.test()
@cocotb.parametrize(case=CASES)
async def test_no_short_tick(dut, case):
    div, frac, half_in, half, edge, refused = case
    h = await reset(dut, PERIOD)
    h.set_input(0, 0)
    try:
        await h.setup_engine(0, assemble(TOGGLE), div=div, frac=frac | (R.FRAC_HALF_IN if half_in else 0),
                             code=R.code_cfg(dpll=edge is not None), lanecfg=R.lane_cfg({0: {"oe"}}),
                             lanein0=R.ui(0), sscfg=R.SS_DPLL_HALF if half else 0)
    except ValueError:
        assert refused, "a good setting was refused"
        return
    div &= 0xFFFF                                # what the chip was given
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))

    async def change():
        old = int(dut.uo_out.value) & 1
        while int(dut.uo_out.value) & 1 == old:
            await ValueChange(dut.uo_out)
        return get_sim_time("ns") / PERIOD

    cocotb.start_soon(h.write(R.glob(R.G_CTRL), 1))
    times = [await change()]
    if edge:
        await ClockCycles(dut.clk, div - (3 if edge == "on the tick" else 7))
        if edge == "before the tick":
            await FallingEdge(dut.clk)
        await Timer(3, unit="ns")
        h.set_input(0, 1)
    for _ in range(3):
        times.append(await change())
    ticks = [round(b - a, 1) for a, b in zip(times, times[1:])]
    dut._log.info("ticks of %s clocks", ticks)
    # an edge before the tick restarts it, so that tick lasts nearly two
    assert min(ticks) > div * 0.99 and (edge != "before the tick" or ticks[0] > div * 1.99), ticks
