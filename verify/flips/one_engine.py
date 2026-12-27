"""One engine is scrambled and brought back while the other three go on sending. Their pins must not notice."""

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

import revive as V
from braavos_host import reset, R
from braavos.bitasm import assemble

# a word at a time from the queue, over and over; the wire falls once per word at least
SEND = assemble("""
.wrap_target
        pull block
        out l0 0
        ld x 15
b:      out l0 tsr
        jmp x-- b
        out l0 1 [3]
.wrap""")
RATE = 25


async def record(dut, clocks, log):
    for _ in range(clocks):
        await FallingEdge(dut.clk)
        log.append(int(dut.uo_out.value) & 0b1110)


async def run(dut, hurt, rng):
    """Engines 1 to 3 repeat a word from their own stores; engine 0 sends five words at the end."""
    h = await reset(dut)
    beat = lambda e: assemble(f".wrap_target\nset l0=0 [{e}]\nset l0=1 [{2 * e}]\nset l0=0 [7]\nset l0=1 [{7 - e}]\n.wrap")  # noqa: E731
    for e in range(1, 4):
        await h.setup_engine(e, beat(e), RATE + e, lanecfg=R.lane_cfg({0: {"oe"}}))
        await h.write(R.glob(R.G_PINSEL + R.uo(e)), R.pinsel(e, 0))
    await h.write(R.glob(R.G_CTRL), 0b1110)
    log = []
    watch = cocotb.start_soon(record(dut, 60000, log))
    if hurt:
        await ClockCycles(dut.clk, 500)
        await FallingEdge(dut.clk)
        V.scramble(dut, rng, only="eng0.")
        await ClockCycles(dut.clk, 200)
        await V.empty(h, [0])
    await h.setup_engine(0, SEND, 4, shift=R.shift_cfg(16, 16, autopull=False), lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL + R.uo(0)), R.pinsel(0, 0))
    words = [rng.getrandbits(16) for _ in range(5)]
    got = []

    async def listen():
        while len(got) < 5:
            while int(dut.uo_out.value) & 1:
                await FallingEdge(dut.clk)
            await ClockCycles(dut.clk, 14, FallingEdge)                # start bit is 2 ticks, then 2 ticks a bit
            w = 0
            for k in range(16):
                w |= (int(dut.uo_out.value) & 1) << k
                await ClockCycles(dut.clk, 8, FallingEdge)
            got.append(w)
    await h.write(R.glob(R.G_CTRL), 1)
    await ClockCycles(dut.clk, 40)
    ear = cocotb.start_soon(listen())
    for w in words:
        await h.write(R.eng(0, R.E_TXFIFO), w)
    await watch
    ear.cancel()
    return log, words, got


@cocotb.test()
async def test_one_engine(dut):
    bad = 0
    calm, words, got = await run(dut, False, random.Random(0))
    assert got == words, (words, got)
    assert len({v >> 1 for v in calm}) == 8
    for k in range(8):
        log, words, got = await run(dut, True, random.Random(k))
        assert log == calm, "another engine's pins changed"
        bad += got != words
        dut._log.info(f"{k}: sent {[hex(w) for w in words]} seen {[hex(w) for w in got]}")
    assert not bad, f"after {bad} of 8 repairs engine 0 sends the wrong words"
