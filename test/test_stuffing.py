# SPDX-License-Identifier: Apache-2.0
"""Bit stuffing in loops of every length: a stuffed bit must last as long as any other.

The replay of a stuffed bit repeats only the OUT or IN, so the engine measures the loop. Engine 0
sends on uo[0], which is wired to ui[0], where engine 1 receives with a loop of the same length."""

import cocotb

from braavos_host import reset, R
from braavos.bitasm import assemble
from wire import Recorder, now, until

DIV = 6                         # clocks per tick
CLOCK_NS = 16.668
N = 5                           # stuff after 5 equal bits, as CAN does
LIMIT = 32                      # ticks: the longest bit that the engine can measure
WORDS = [0x0FC2, 0xFFFF, 0x0000, 0x551F]        # first bits 0 and 1, long runs, runs that a stuffed bit starts


def loop(op, ticks, tail):
    """A loop of `ticks` ticks per bit: the op, waiting instructions and a one-tick jump."""
    rest = ticks - 1
    lines = []
    while rest:
        n = min(rest, 8)
        lines.append(f"        {'nop' if lines else op} [{n - 1}]")
        rest -= n
    return "bit:\n" + "\n".join(lines) + f"\n        jmp {tail}\n"


def stuffed(bits):
    """The bits on the wire, and which of them are stuffed."""
    out, marks, run, last = [], [], 0, None
    for b in bits:
        if run == N:
            out.append(last ^ 1)
            marks.append(1)
            run, last = 1, last ^ 1
        run = run + 1 if b == last else 1
        last = b
        out.append(b)
        marks.append(0)
    return out, marks


async def over_the_wire(dut, ticks, code, half_ticks=None, programs=None):
    """Returns (edges on the wire in ns, the words engine 1 received). `ticks` is the longest bit."""
    h = await reset(dut)
    h.set_input(0, 1)
    if programs:
        send, receive = programs
    elif half_ticks:              # Manchester: the op runs twice per bit, the jump makes the second half longer
        send = f"bit: out l0 tsr [{half_ticks - 1}]\n jmp txavail bit\n halt\n"
        # The first bit is a 0, so the line falls in its middle: start in the first half of the second bit
        first = half_ticks + 1 + half_ticks // 2
        skip = f" wait fall l0 resync [{min(first, 8) - 1}]\n" + (f" nop [{first - 9}]\n" if first > 8 else "")
        receive = skip + f"bit: in l0 dec [{half_ticks - 1}]\n jmp always bit\n"
        ticks = 2 * half_ticks + 1
    else:
        send = loop("out l0 tsr", ticks, "txavail bit") + " halt\n"
        middle = min(max(ticks // 2 - 1, 0), 7)
        receive = f" wait fall l0 resync [{middle}]\n" + loop("in l0 dec", ticks, "always bit")
    await h.setup_engine(0, assemble(send), div=DIV, shift=R.shift_cfg(tx_bits=16),
                         code=R.code_cfg(tx=code, stuff_n=N, tx_stuff=True), lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.setup_engine(1, assemble(receive), div=DIV, shift=R.shift_cfg(rx_bits=16),
                         code=R.code_cfg(rx=code, stuff_n=N, rx_destuff=True), lanein0=R.lane_in(R.ui(0)))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    for w in WORDS:
        await h.write(R.eng(0, R.E_TXFIFO), w)
    rec = Recorder(dut.uo_out, lambda v: v & 1)

    async def wire():
        seen = 0
        while True:
            if len(rec.wave) != seen:
                seen = len(rec.wave)
                h.set_input(0, rec.wave[-1][1])
            await until(now() + CLOCK_NS / 4)
    cocotb.start_soon(wire())
    await h.write(R.glob(R.G_CTRL), 0b0011)
    await until(now() + (16 * len(WORDS) + 20) * ticks * DIV * CLOCK_NS)
    got = [await h.read(R.eng(1, R.E_RXFIFO)) for _ in WORDS]
    return rec.wave, got


def data_bits():
    return [w >> i & 1 for w in WORDS for i in range(16)]


def levels(wave, count, cell_ns):
    """Level in the middle of each cell, and how far the worst edge is from a cell boundary."""
    start = next(t for t, v in wave if v == 0)
    edges = [(t - start, v) for t, v in wave if t >= start]
    edges = [(t, v) for t, v in edges if t < count * cell_ns - 1]
    worst = max(abs(t - round(t / cell_ns) * cell_ns) for t, _ in edges)
    return [[v for t, v in edges if t <= (i + 0.5) * cell_ns][-1] for i in range(count)], worst


@cocotb.test()
@cocotb.parametrize(ticks=[2, 3, 8, 9, 15, 16, 17, 31, 32])
async def test_stuffed_bits_last_as_long_as_the_loop(dut, ticks):
    wave, got = await over_the_wire(dut, ticks, "raw")
    want, marks = stuffed(data_bits())
    assert sum(marks) >= 7
    seen, worst = levels(wave, len(want), ticks * DIV * CLOCK_NS)
    assert seen == want and worst < 1, f"an edge is {worst:.0f} ns off"
    assert got == WORDS, [hex(g) for g in got]


@cocotb.test()
async def test_a_stuffed_bit_lasts_32_ticks_at_most(dut):
    """The documented limit: in a loop of 34 ticks the first stuffed bit is 2 ticks short."""
    wave, _ = await over_the_wire(dut, LIMIT + 2, "raw")
    want, marks = stuffed(data_bits())
    tick = DIV * CLOCK_NS
    ends = [0]
    for m in marks:
        ends.append(ends[-1] + (LIMIT if m else LIMIT + 2) * tick)
    start = next(t for t, v in wave if v == 0)
    edges = [t - start for t, v in wave if start < t < start + ends[-1] - 1]
    expected = [ends[i] for i in range(1, len(want)) if want[i] != want[i - 1]]
    assert len(edges) == len(expected) and all(abs(a - b) < 1 for a, b in zip(edges, expected))


@cocotb.test()
@cocotb.parametrize(half_ticks=[3, 8])
async def test_stuffed_manchester_bits_last_as_long_as_the_loop(dut, half_ticks):
    """Two halves per bit and then a jump: the stuffed bit gets the jump's tick too."""
    wave, got = await over_the_wire(dut, 0, "manchester", half_ticks)
    want, _ = stuffed(data_bits())
    tick = DIV * CLOCK_NS
    start = next(t for t, v in wave if v == 0)
    # the first bit is a 0, high then low, so the first edge is its middle
    cell, first = (2 * half_ticks + 1) * tick, start - half_ticks * tick
    at = lambda t: [v for u, v in wave if u <= t][-1]
    halves = [(at(first + i * cell + half_ticks * tick / 2), at(first + i * cell + (half_ticks * 1.5) * tick)) for i in range(len(want))]
    assert [w >> i & 1 for w in got for i in range(16)][:-1] == data_bits()[1:], [hex(g) for g in got]
    assert halves == [(1 - b, b) for b in want]
    edges = {round((t - first) / tick, 3) for t, _ in wave if start <= t < first + len(want) * cell - 1}
    assert all(e % (2 * half_ticks + 1) in (0, half_ticks) for e in edges), sorted(edges)


# ---------------------------------------------------------------------------------------------
# Stalls and loops of different lengths: which gap a stuffed bit gets
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_stuffed_bits_follow_a_change_of_loop(dut):
    """12 bits in a loop of 4 ticks, the rest in one of 9. A stuffed bit lasts as long as the gap before it."""
    send = " ld x 11\na: out l0 tsr [2]\n jmp x-- a\nb: out l0 tsr [7]\n jmp txavail b\n halt\n"
    receive = " ld x 11\n wait fall l0 resync [1]\na: in l0 dec [2]\n jmp x-- a\nb: in l0 dec [7]\n jmp always b\n"
    wave, got = await over_the_wire(dut, 9, "raw", programs=(send, receive))
    want, marks = stuffed(data_bits())
    ends, sent, seen = [0], 0, {4: 0, 9: 0}
    for m in marks:
        ticks = 4 if sent < 12 else 9
        seen[ticks] += m
        sent += not m
        ends.append(ends[-1] + ticks * DIV * CLOCK_NS)
    assert all(seen.values()), seen
    start = next(t for t, v in wave if v == 0)
    edges = [t - start for t, v in wave if start < t < start + ends[-1] - 1]
    expected = [ends[i] for i in range(1, len(want)) if want[i] != want[i - 1]]
    assert len(edges) == len(expected) and all(abs(a - b) < 1 for a, b in zip(edges, expected)), (edges, expected)
    assert got == WORDS, [hex(g) for g in got]


@cocotb.test()
@cocotb.parametrize(learned=[False, True])
async def test_sending_a_stuffed_bit_after_a_stall(dut, learned):
    """The loop takes 4 ticks, its OUT 3. A stall before the stuffed bit does not matter if two bits came
    without one before. If every bit so far had a stall, nothing was measured and it lasts 3 ticks."""
    h = await reset(dut)
    await h.setup_engine(0, assemble("bit: out l0 tsr [2]\n jmp always bit\n"), div=DIV, shift=R.shift_cfg(tx_bits=1),
                         code=R.code_cfg(stuff_n=N, tx_stuff=True), lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    fast = 3 if learned else 0
    for _ in range(fast):
        await h.write(R.eng(0, R.E_TXFIFO), 0)
    rec = Recorder(dut.uo_out, lambda v: v & 1)
    await h.write(R.glob(R.G_CTRL), 1)
    for _ in range(N + 1 - fast):                          # a write takes far longer than a bit: the engine stalls
        await h.write(R.eng(0, R.E_TXFIFO), 0)
    await until(now() + 20 * DIV * CLOCK_NS)
    (rise, _), (fall, _) = rec.wave[-2:]                   # five 0s, the stuffed 1, the sixth 0
    assert [v for _, v in rec.wave[-3:]] == [0, 1, 0]
    assert abs(fall - rise - (4 if learned else 3) * DIV * CLOCK_NS) < 1, (fall - rise) / CLOCK_NS


@cocotb.test()
@cocotb.parametrize(learned=[False, True])
async def test_receiving_a_stuffed_bit_after_a_stall(dut, learned):
    """The same for IN. The line falls 3.5 ticks after the stuffed bit was sampled, so the next sample
    is 1 after 3 ticks and 0 after 4."""
    h = await reset(dut)
    fast = 3 if learned else 0
    program = f" ld x {fast - 1}\nfast: in l0 dec [2]\n jmp x-- fast\n" if fast else ""
    program += f" ld y {N - fast}\nslow: wait rise l1 resync\n in l0 dec [2]\n jmp y-- slow\n halt\n"
    await h.setup_engine(1, assemble(program), div=DIV, shift=R.shift_cfg(rx_bits=N + 1),
                         code=R.code_cfg(stuff_n=N, rx_destuff=True), lanein0=R.lane_in(R.ui(0), R.ui(1)))
    await h.write(R.glob(R.G_CTRL), 0b0010)
    tick = DIV * CLOCK_NS
    await until(now() + 40 * tick)
    for i in range(N + 1 - fast):
        h.set_input(0, i == N - fast)                      # the last one is the stuffed bit
        h.set_input(1, 1)
        await until(now() + 4.5 * tick + 3 * CLOCK_NS)     # sampled one tick after the edge
        h.set_input(0, 0)
        h.set_input(1, 0)
        await until(now() + 10 * tick)
    got = await h.read(R.eng(1, R.E_RXFIFO))
    assert got == (0 if learned else 1 << N), hex(got)
