# SPDX-License-Identifier: Apache-2.0
"""The second memory, 0x0200 to 0x03FF: data for the host, the byte-engine and the feeder."""

import random

import cocotb
from cocotb.triggers import ClockCycles

import test_eth10 as E
import test_shaky_eth as S
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from braavos_host import R, reset


PIECES = (0x0000, 0x01E0, 0x0200, 0x03E0)        # 32 words each: both ends of both memories


async def fill(h, seed):
    r = random.Random(seed)
    want = {at: [r.getrandbits(16) for _ in range(32)] for at in PIECES}
    await h.write(0x01E0, want[0x01E0] + want[0x0200])          # in one go across the border
    await h.write(0x0000, want[0x0000])
    await h.write(0x03E0, want[0x03E0])
    return want


@cocotb.test()
async def test_both_memories_hold(dut):
    """The same places in the two memories keep different words."""
    h = await reset(dut)
    want = await fill(h, 1)
    assert await h.read(0x01E0, 64) == want[0x01E0] + want[0x0200]
    assert await h.read(0x0000, 32) == want[0x0000]
    assert await h.read(0x03E0, 32) == want[0x03E0]


COPY = """
        li   r1, 0x01F0        ; 16 words in the first memory, 16 in the second
        li   r2, 0x0390
        ldi  r3, 32
next:   ld   r4, [r1+0]
        addi r4, r4, 1
        st   r4, [r2+0]
        ld   r5, [r2+0]
        st   r5, [r1+0]
        addi r1, r1, 1
        addi r2, r2, 1
        addi r3, r3, -1
        bne  next
        halt
"""


@cocotb.test()
@cocotb.parametrize(fast=[0, 1])
async def test_byte_engine_uses_both(dut, fast):
    """Loads and stores on both sides of the border. Words at the same place in the other memory, the program too, stay."""
    h = await reset(dut)
    want = await fill(h, 2)
    program = basm(COPY)[0]
    assert len(program) <= 32
    await h.write(R.SRAM_BASE, program)
    await h.write(0x0190, [0x5555] * 32)            # the place of the copy, in the other memory
    await h.write(R.glob(R.G_CTRL), 0x100 | fast << 11)
    await ClockCycles(dut.clk, 2500)
    both = want[0x01E0] + want[0x0200]
    both[16:48] = [(w + 1) & 0xFFFF for w in both[16:48]]
    assert await h.read(0x01E0, 64) == both
    assert await h.read(0x0390, 32) == both[16:48]
    assert await h.read(0x0190, 32) == [0x5555] * 32
    assert await h.read(R.SRAM_BASE, len(program)) == program


@cocotb.test()
async def test_feeder_uses_both(dut):
    """Channel 0 sends words of the second memory, channel 1 stores what comes back in it, channel 2 in the first."""
    h = await reset(dut)
    r = random.Random(3)
    want = [r.getrandbits(16) for _ in range(40)]
    want[0] &= 0xFFFE                               # the line rests at 1, so the first bit is a 0
    await h.write(0x0210, want)
    await h.setup_engine(0, assemble(".wrap_target\n out l0 tsr [3]\n.wrap"), div=2, shift=R.shift_cfg(tx_bits=16, autopull=True, autopush=False),
                         lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    for e in (1, 2):
        await h.setup_engine(e, assemble(" wait low l0 resync [1]\n.wrap_target\n in l0 [3]\n.wrap"), div=2,
                             shift=R.shift_cfg(rx_bits=16, autopush=True, autopull=False), lanein0=R.lane_in(R.uo(0)))
    feed = R.glob(0xC0)
    await h.write(R.SRAM_BASE + 0x100, [0] * 64)
    await h.write(0x0300, [0] * 64)
    for ch, eng, place, d in ((1, 1, 0x0300, 1), (2, 2, 0x0100, 1), (0, 0, 0x0210, 0)):
        await h.write(feed + 4 * ch + 1, [place, 40])
        assert await h.read(feed + 4 * ch + 1) == place
        await h.write(feed + 4 * ch, eng | d << 2 | 1 << 7)
    await h.write(R.glob(R.G_CTRL), 7)
    await ClockCycles(dut.clk, 40 * 16 * 8 + 400)
    assert await h.read(0x0300, 40) == want
    assert await h.read(0x0100, 40) == want


@cocotb.test()
async def test_longest_frame(dut):
    """Ethernet's longest frame, 1,518 bytes, with edges off by up to 13.5 ns: 763 words, more than one memory holds."""
    f = E.random_frame(1500, 1500)
    assert len(f) == 1518
    assert await S.listen(dut, f, 100, seed=1500) == f
