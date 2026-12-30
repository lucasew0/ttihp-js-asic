"""One short test for every part that came after v0.1, made to run on the finished gates too: only pins and registers are looked at.
verify/ has the long tests of the same parts."""
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm

FEED = R.glob(0xC0)                                     # channel k at + 4 * k: CTRL, ADDR, LEFT, KEPT
RUN, ENDLESS, TO_MEMORY, LOOK, HOLD = 0x80, 8, 4, 0x400, 0x2000
AHEAD = 0x800
FIRST = 143
CTRL = R.glob(R.G_CTRL)


def ring(words):
    return words.bit_length() - 2 << 4


@cocotb.test()
async def test_lookup(dut):
    """An SPI register device without software: the address that comes in goes to memory, and what lies there is the answer."""
    h, rng = await reset(dut), random.Random(1)
    table = [rng.getrandbits(16) for _ in range(32)]
    await h.write(64, table)
    program = assemble("""
        .wrap_target
        wait fall l2
        ld x 4
a:      wait rise l0
        in l1
        jmp x-- a
        ld x 15
b:      out l3 tsr
        wait rise l0
        jmp x-- b
        .wrap""")
    h.set_inputs(1 << 2)
    await h.setup_engine(0, program, div=1, shift=R.shift_cfg(tx_bits=0, rx_bits=5, tx_lsb=False, rx_lsb=False), lanecfg=R.lane_cfg({3: {"oe"}}),
                         lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2), R.ui(4)))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 3))
    await h.write(FEED + 1, [64, 1])
    await h.write(FEED, LOOK | RUN | ring(32))
    await h.write(CTRL, 1)
    for a in rng.sample(range(32), 8):
        got = 0
        h.set_input(2, 0)
        await ClockCycles(dut.clk, 8)
        for k in range(21):
            h.set_input(1, a >> 4 - k & 1 if k < 5 else 0)
            await ClockCycles(dut.clk, 8)
            got = got << 1 | int(dut.uo_out.value) & 1
            h.set_input(0, 1)
            await ClockCycles(dut.clk, 8)
            h.set_input(0, 0)
        h.set_input(2, 1)
        await ClockCycles(dut.clk, 20)
        assert got & 0xFFFF == table[a], (a, hex(got))


@cocotb.test()
async def test_keep_and_undo(dut):
    """The feeder goes back to the last good message, also round the end of a ring."""
    h = await reset(dut)
    await h.write(64, list(range(64)))
    program = assemble("wait doorbell\npull block\npull block\nkeep tx\nirq\nwait !doorbell\npull block\nundo tx\nirq\nhalt")
    await h.setup_engine(0, program, div=1, shift=R.shift_cfg(0, 0, autopull=False, autopush=False), lanecfg=R.lane_cfg({0: {"oe"}}), lanein0=R.lane_in(R.uio(0)))
    await h.write(FEED + 1, [64 + 14, 5])
    await h.write(FEED, HOLD | RUN | 3 << 4)
    assert await h.read(FEED, 4) == [HOLD | RUN | 3 << 4, 64 + 2, 1, 64 + 14]       # four words wait in the queue
    await h.write(CTRL, 1)
    await h.write(R.eng(0, R.E_FLAGS), 0x100)
    ctrl, _, left, kept = await h.read(FEED, 4)
    assert (ctrl & 0x280, left, kept) == (0x200, 0, 64)
    await h.write(R.eng(0, R.E_FLAGS), 0x208)
    ctrl, addr, left, kept = await h.read(FEED, 4)
    assert (ctrl & 0x280, addr, left, kept) == (0x200, 64 + 3, 0, 64)                # the last three came again
    assert await h.read(R.eng(0, R.E_TXFIFO)) == 3


@cocotb.test()
async def test_checksum_inside_the_frame(dut):
    """Engine 0 sends two words and their checksum with stuffed bits, engine 1 compares it bit by bit; both feeder channels work."""
    h = await reset(dut)
    code = R.code_cfg("nrzi", "nrzi", 6, True, True, True)
    shift = R.shift_cfg(0, 0)
    send = assemble("crcinit tx\nset l0=1 [7]\nmode txstuff\nset l0=0 [3]\nld x 31\nld y 14\nset l1=0\na: out l0 tsr crc [2]\njmp x-- a\n"
                    "b: out l0 sum [2]\njmp y-- b\nhalt")
    listen = assemble("crcinit rx\nmode rxdestuff\nld x 31\nld y 14\nwait low l0\nwait low l1 resync\nnop\na: in l0 dec crc [2]\njmp x-- a\n"
                      "b: in l0 dec sum [2]\njmp y-- b\njmp badsum bad\nirq\nbad: halt")
    for damage in (0, 1):
        words = [0xFFFF, 0x7C1F]
        await h.write(CTRL, 0)
        await h.setup_engine(0, send, div=6, shift=shift, code=code, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
        await h.setup_engine(1, listen, div=6, shift=shift, code=code, lanein0=R.lane_in(R.uo(0), R.uo(1)))
        await h.write(R.glob(R.G_PINSEL) + R.uo(0), [R.pinsel(0, 0), R.pinsel(0, 1)])
        await h.write(R.eng(0, R.E_PC), 0b1111)
        for unit, start in ((0, 0x3FFF), (1, 0x3FFF ^ damage)):
            await h.write(R.glob((R.CRC0, R.CRC1)[unit]), [14 | 0x40 | unit << 7 | unit << 9, 0x4599, 0, start, 0])
        await h.write(R.eng(1, R.E_FLAGS), 15)
        await h.write(0x40, words)
        await h.write(0x80, [0, 0])
        await h.write(FEED + 5, [0x80, 2])
        await h.write(FEED + 4, RUN | TO_MEMORY | 1)
        await h.write(FEED + 1, [0x40, 2])
        await h.write(FEED, RUN)
        await h.write(CTRL, 3)
        await ClockCycles(dut.clk, 6 * 4 * 60)
        assert await h.read(R.eng(1, R.E_CTRL)) == 0
        assert await h.read(0x80, 2) == words
        assert await h.read(R.eng(1, R.E_FLAGS)) >> 3 & 1 == 1 - damage


@cocotb.test()
async def test_twins(dut):
    """A copy that agrees goes unnoticed. One that has a different program is noticed at its first difference, and the pins are let go."""
    h = await reset(dut)
    same, other = (assemble(f"set l0=0\nld x 9\na: jmp x-- a\nset l0={v}\nh: jmp h") for v in (0, 1))
    for program, differs in (same, 0), (other, 1):
        await h.write(CTRL, 0)
        await h.write(R.glob(R.TWIN), 0)
        await h.load_bits(1, program)
        await h.load_bits(0, same)
        await h.write(R.glob(R.TWIN), 0x11)
        await h.write(R.eng(0, R.E_START), [same.start, same.wrap_target << 8 | same.wrap, 1, 0, 0, 0, R.lane_cfg({0: {"oe"}}), 0, 0, 0])
        await h.write(R.glob(R.G_PINSEL) + 2, R.pinsel(0, 0))
        await h.write(CTRL, 1)
        await ClockCycles(dut.clk, 40)
        assert await h.read(R.glob(R.TWIN)) >> 8 & 3 == differs
        assert int(dut.uio_oe.value) >> 2 & 1 == 1 - differs


@cocotb.test()
async def test_search(dut):
    """The second checksum unit finds how many places away a flipped bit is."""
    h = await reset(dut)
    poly, value, places = 0x1021, 1, 77
    wanted = value
    for _ in range(places):
        wanted = (wanted << 1 ^ (poly if wanted >> 15 else 0)) & 0xFFFF
    await h.write(R.glob(R.CRC1), [15 | 0x800, poly, 0, wanted, 0, value, 0])
    await h.write(R.glob(R.CRC1) + 7, 1000)
    await ClockCycles(dut.clk, 200)
    assert await h.read(R.glob(R.CRC1) + 5, 3) == [wanted, 0, 1000 - places]


@cocotb.test()
async def test_guard_and_restart(dut):
    """A pin makes a lane let go and starts the program again, seen at the pins only."""
    h = await reset(dut)
    h.set_input(0, 0)
    await h.setup_engine(1, assemble("set l0=0 l1=0\nld x 3\na: jmp x-- a\nset l0=1\nh: jmp h"), div=1, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + 2, [R.pinsel(1, 0), R.pinsel(1, 1)])
    await h.write(R.glob(R.GUARD) + 1, R.ui(0) | 1 << 5 | 1 << 6 | 1 << 8 | 2 << 12)
    await h.write(CTRL, 2)
    await ClockCycles(dut.clk, 20)
    for _ in range(3):
        assert int(dut.uio_oe.value) >> 2 & 3 == 3 and int(dut.uio_out.value) >> 2 & 1 == 1
        h.set_input(0, 1)
        levels = ""
        for _ in range(20):
            await FallingEdge(dut.clk)
            levels += str(int(dut.uio_out.value) >> 2 & 1)
        assert "10" in levels and levels.endswith("1111") and int(dut.uio_oe.value) >> 2 & 3 == 1
        h.set_input(0, 0)
        await ClockCycles(dut.clk, 10)


@cocotb.test()
async def test_fetch_ahead(dut):
    """The byte-engine's program does the same with fetch ahead, in fewer clocks."""
    h, rng = await reset(dut), random.Random(2)
    numbers, took = [rng.getrandbits(16) for _ in range(24)], []
    await h.write(0x100, numbers)
    code, _ = basm("ldi r1, 0\nldi r2, 0\nlui r2, 1\naddi r3, r2, 24\nout r1, 0xB8\n"
                "l: ld r4, [r2+0]\nadd r1, r4\nxor r1, r2\nst r1, [r2+24]\naddi r2, r2, 1\nmov r5, r3\nsub r5, r2\nbne l\n"
                "in r4, 0xB8\nst r4, [r2+0]\nhalt")
    want, total = [], 0
    for k, v in enumerate(numbers):
        total = (total + v & 0xFFFF) ^ 0x100 + k
        want.append(total)
    for ahead in (0, AHEAD):
        await h.write(CTRL, 0)
        await h.write(0, code)
        await h.write(CTRL, ahead | 0x500)
        await ClockCycles(dut.clk, 3000)
        took.append(await h.read(0x100 + 24))
        assert await h.read(0x100 + 25, 23) == want[1:]
    dut._log.info("%d clocks, with fetch ahead %d", *took)
    assert 100 < took[1] < 0.8 * took[0]


@cocotb.test()
async def test_late(dut):
    """A word that comes while the wire already waits for it raises LATE; one that is there in time does not."""
    h = await reset(dut)
    await h.setup_engine(0, assemble(".wrap_target\nout l0 tsr\n.wrap"), div=40, shift=R.shift_cfg(16, 16), lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.eng(0, R.E_TXFIFO), 0x5555)
    await h.write(R.eng(0, R.E_TXFIFO), 0x3333)
    await h.write(CTRL, 1)
    await ClockCycles(dut.clk, 40 * 20)
    assert await h.read(R.eng(0, R.E_STATUS)) >> 14 & 1 == 0
    await ClockCycles(dut.clk, 40 * 20)
    await h.write(R.eng(0, R.E_TXFIFO), 0x1111)
    assert await h.read(R.eng(0, R.E_STATUS)) >> 14 & 1 == 1


@cocotb.test()
async def test_start_meets_halt(dut):
    """The host starts the byte-engine again, with and without a reset, on every clock around the one on which it halts."""
    h = await reset(dut)
    h.half = 2
    code, _ = basm("again: ldi r3, 60\nw: addi r3, r3, -1\nbne w\nld r1, [r0+20]\naddi r1, r1, 1\nst r1, [r0+20]\nldi r2, 1\naddi r2, r2, 1\n"
                   "halt\nb again")
    await h.write(0, code)
    for again, before in ((0x100, FIRST), (0x500, FIRST - 5)):
        rounds = []
        for wait in range(before, before + 10):
            await h.write(20, 0)
            await h.write(CTRL, AHEAD | 0x500)
            await ClockCycles(dut.clk, wait)
            await h.write(CTRL, again)
            await ClockCycles(dut.clk, 700)
            h.half = 6
            assert await h.read(CTRL) >> 8 & 1 == 0, f"{again:#x} after {wait}: it says that it runs"
            rounds.append(await h.read(20))
            h.half = 2
        dut._log.info("%#x: %s", again, rounds)
        first = rounds.index(2)
        assert 0 < first and rounds == [1] * first + [2] * (10 - first), rounds
