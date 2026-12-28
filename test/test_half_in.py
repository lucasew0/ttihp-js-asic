"""Inputs on half clocks: pins are also read on the falling edge, so a fast receiver finds each bit closer to its middle."""

import cocotb
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time

from braavos_host import reset, R
from braavos.bitasm import assemble

CLOCK = 16.668
RX = ".wrap_target\nwait fall l0 resync\nnop\n" + "in l0\n" * 8 + ".wrap"
# Tick (in 1/256 clocks) whose samples stay nearest the middles, on whole and on half clocks
TICK = {21.0: (299, 317), 23.0: (330, 350), 27.0: (403, 414)}


async def heard(dut, bit_ns, half, words, phase, off=0.0, inverted=False):
    """Send words as 8N1 on ui[0] with bits of bit_ns, the sender `off` wrong; what the engine received.
    `inverted`: the line is upside down and the engine turns it over."""
    h = await reset(dut)
    h.set_input(0, 1 ^ inverted)
    f = TICK[bit_ns][half] if bit_ns in TICK else round(bit_ns / CLOCK * 256)
    await h.setup_engine(0, assemble(RX), div=f >> 8, frac=f & 255, lanein0=R.lane_in(R.ui(0)),
                         lanecfg=R.lane_cfg({0: {"inv_in"} if inverted else set()}),
                         shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False))
    await h.write(R.eng(0, R.E_DIV_FRAC), f & 255 | half << 13)
    await h.write(R.eng(0, R.E_SSCFG), R.SS_DPLL_HALF)
    await h.write(R.glob(R.G_CTRL), 1)
    got = []
    for k, w in enumerate(words):
        await Timer(round(500_000 + (phase + k * 1.7) % CLOCK * 1000), unit="ps")
        t = get_sim_time("ps")
        for b in [0] + [w >> i & 1 for i in range(8)] + [1, 1]:
            h.set_input(0, b ^ inverted)
            t += bit_ns * (1 + off) * 1000
            await Timer(max(1, round(t - get_sim_time("ps"))), unit="ps")
        got.append(await h.read(R.eng(0, R.E_RXFIFO)))
    return got


WORDS = [0x55, 0xA7, 0x31, 0xFE, 0x01, 0xC8, 0x92, 0x6D] * 4


async def wrong(dut, bit_ns, half, inverted=False):
    n = 0
    for off in (-0.015, 0.015):
        n += sum(a != b for a, b in zip(await heard(dut, bit_ns, half, WORDS, 0.3, off, inverted), WORDS))
    return n


@cocotb.test()
@cocotb.parametrize(bit_ns=[21.0, 23.0, 27.0])
async def test_fast_receive(dut, bit_ns):
    """Bits of 1.26 to 1.6 clocks from a sender 1.5 % off, words at every phase of the clock: whole clocks lose words, half clocks none."""
    whole, half = [await wrong(dut, bit_ns, x) for x in (0, 1)]
    dut._log.info(f"RESULT {bit_ns} ns: wrong words of {2 * len(WORDS)}: {whole} on whole clocks, {half} on half clocks")
    assert half == 0 and whole > 0


@cocotb.test()
async def test_fast_receive_upside_down(dut):
    """The same on an inverted line."""
    assert await wrong(dut, 23.0, 1, inverted=True) == 0


@cocotb.test()
@cocotb.parametrize(bit_ns=[104.2, 433.0])
async def test_slow_receive_is_unchanged(dut, bit_ns):
    assert [await wrong(dut, bit_ns, x) for x in (0, 1)] == [0, 0]
