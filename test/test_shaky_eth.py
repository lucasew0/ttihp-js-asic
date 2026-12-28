# SPDX-License-Identifier: Apache-2.0
"""10BASE-T with edges as shaky as the standard allows at the receiver, 13.5 ns either way: gentle clock recovery.

An edge that restarts the tick hands its whole error on to the next samples; with gentle recovery it hands on an
eighth, so many edges are averaged."""

import cocotb

import test_eth10 as E
from braavos_host import R

JITTER_NS = 13.5
real_setup = E.setup_rx

# The first few bits come while the ticks still move into place, and one of them can look like a Manchester error,
# which the listener takes for the end of the frame. So it forgets errors in the first word, which is preamble.
E.SNIFFER = E.SNIFFER.replace("word:   waitev", """        waitev 0x01
        ldi  r1, 4
        out  r1, RX_FLAG
word:   waitev""", 1).replace("ldi  r1, 0\n        out  r1, RX_CTRL", "out  r0, RX_CTRL")


async def setup_rx(h):
    await real_setup(h)
    R.check_divider(3, R.FRAC_HALF_IN, R.SS_GENTLER)
    await h.write(R.eng(E.RX, R.E_DIV_FRAC), R.FRAC_HALF_IN)
    await h.write(R.eng(E.RX, R.E_SSCFG), R.SS_GENTLER)


async def listen(dut, frame, ppm, seed, gentle=True):
    E.setup_rx = setup_rx if gentle else real_setup
    try:
        return await E.sniff(dut, frame, ppm=E.CHIP_CLOCK_PPM + ppm, jitter_ns=JITTER_NS, seed=seed)
    except AssertionError as why:
        assert str(why).startswith(("no SFD", "log holds", "no frame")), why
        return None
    finally:
        E.setup_rx = real_setup


@cocotb.test()
@cocotb.parametrize(ppm=[-200, 0, 200])
async def test_shaky_eth(dut, ppm):
    """Every frame is read, with the sender's clock up to 200 ppm off."""
    for s in range(6):
        f = E.random_frame(7100 + s, 46 + 40 * s)
        assert await listen(dut, f, ppm, seed=7200 + s) == f, s


@cocotb.test()
async def test_shaky_eth_needs_gentle(dut):
    """Control: with whole restarts most of these frames are lost."""
    ok = 0
    for s in range(6):
        f = E.random_frame(7100 + s, 46 + 40 * s)
        ok += await listen(dut, f, 200, seed=7200 + s, gentle=False) == f
    assert ok <= 3, ok
