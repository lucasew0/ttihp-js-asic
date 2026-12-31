"""The learner: the head of RECALL behind the bit-engines' FIFOs, sharing the SRAM with the byte-engine."""
import random

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from braavos_host import reset, R
from braavos.byteasm import assemble as basm

MODE, SELF, LEN, NOTE, LSTAT, VOICES = 0xA8, 0xA9, 0xAA, 0xAB, 0xAC, 0xAD
LEARN, SPEAK, STRICT, HALF = 1, 2, 4, 0x100


def predict(trace, ctx, K=8):
    """The definition. trace: list of (word, wildcard), ctx: words so far, oldest first.
    Returns (match length, predicted word, ambiguous, the end of the trace matches longer)."""
    def past(seq, end, k):
        return seq[end - 1 - k] if end - 1 - k >= 0 else None

    def agree(t, c):
        if t is None or c is None:
            return t is None and c is None
        return t[0] >> 8 == c >> 8 and (t[1] or t[0] & 0xFF == c & 0xFF)

    def match(i):
        m = 0
        while m < K and agree(past(trace, i, m), past(ctx, len(ctx), m)):
            m += 1
        return m
    places = [(match(i), i) for i in range(len(trace))]
    m, i = max(places)
    return m, trace[i][0], len({trace[j][0] for q, j in places if q == m}) > 1, match(len(trace)) > m


BUSY = """
        li   r1, 0x40
loop:   ld   r2, [r1]
        addi r2, r2, 1
        st   r2, [r1]
        addi r3, r3, 1
        st   r3, [r1+1]
        b    loop
"""


@cocotb.test()
@cocotb.parametrize(busy=[False, True])
async def test_learner_matches_definition(dut, busy):
    """Random traces and contexts, with the byte-engine or the host fighting for the same memory."""
    h = await reset(dut)
    rng = random.Random(1 + busy)
    g, u = R.glob, dut.user_project
    if busy:
        await h.write(R.SRAM_BASE, basm(BUSY)[0])
        await h.write(R.SRAM_BASE + 0x40, [0, 0])
        await h.write(g(R.G_CTRL), 0x100)
    await h.write(g(SELF), 3 << 3)                                # nobody speaks
    follows = 0
    for _ in range(8):
        n = rng.choice([1, 2, 5, 12, 20])
        tr = [((2 << 8) | rng.choice([1, 2, 3]), rng.random() < 0.15) for _ in range(n)]
        await h.write(g(MODE), HALF)
        await h.write(R.SRAM_BASE + 256, [w | wild << 13 for w, wild in tr])
        await h.write(g(LEN), n)
        await h.write(g(MODE), HALF | SPEAK)
        await ClockCycles(dut.clk, 600)                           # switching it on is a first scan
        ctx, at = [], rng.randrange(n)
        for _ in range(12):
            at = (at + 1) % n if rng.random() < 0.8 else rng.randrange(n)     # mostly go along with the trace
            v = tr[at][0] & 0xFF
            cocotb.start_soon(h.write(g(NOTE), 2 << 8 | v))
            await RisingEdge(u.l_done)
            await ClockCycles(dut.clk, 1)
            ctx.append(2 << 8 | v)
            fast = int(u.u_learn.fast.value)
            m, w, amb, end = predict(tr, ctx, 64 if fast else 8)
            follows += fast
            got = (int(u.l_best.value), int(u.lrn_pred.value), int(u.l_amb.value))
            assert got == (min(m, 8), w, int(amb)) and not (fast and amb), (tr, ctx, got, (m, w, amb))
            await ClockCycles(dut.clk, 150)
            r = await h.read(R.SRAM_BASE + 256, n) if rng.random() < 0.3 else None      # the host reads through it all
            assert r is None or (r if n > 1 else [r]) == [w | wild << 13 for w, wild in tr]
    assert follows > 0          # 8 with some random traces
    if busy:
        await h.write(g(R.G_CTRL), 0x200)
        a, b = await h.read(R.SRAM_BASE + 0x40, 2)
        assert a > 500 and 0 <= a - b <= 1, (a, b)                # the byte-engine lost nothing


@cocotb.test()
async def test_learner_fills_up(dut):
    """While learning, every word is stored once and in order, nothing after the end, with a busy byte-engine."""
    h = await reset(dut)
    g = R.glob
    await h.write(R.SRAM_BASE, basm(BUSY)[0])
    await h.write(R.SRAM_BASE + 0x40, [0, 0])
    await h.write(R.SRAM_BASE + 0xFF, 0xBEEF)
    await h.write(g(LEN), 250)
    await h.write(g(R.G_CTRL), 0x100)
    await h.write(g(MODE), HALF | LEARN)
    for i in range(9):
        await h.write(g(NOTE), 0x1100 + i)
    assert await h.read(g(LEN)) == 256
    assert await h.read(R.SRAM_BASE + 256 + 250, 6) == [0x1100 + i for i in range(6)]
    assert await h.read(R.SRAM_BASE + 0xFF) == 0xBEEF
