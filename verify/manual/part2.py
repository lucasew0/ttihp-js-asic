"""docs/architecture.md, section 4: the bit-engine's state, its instructions, timing, line coding"""

from bench import Chip, R, gaps, when
from braavos.bitasm import assemble
from quotes import leave, says

A = "architecture"
HALT = assemble("halt").words[0]


def word(*parts):
    """(value, highest bit, lowest bit), ... put together; a value has to fit"""
    out = 0
    for v, hi, lo in parts:
        assert 0 <= v < 2 << hi - lo and hi <= 15, (v, hi, lo)
        out |= v << lo
    return out


def next_to_each_other(*fields):
    """Fields from the left to the right without a gap"""
    for (_, lo), (hi, _) in zip(fields, fields[1:]):
        assert lo == hi + 1, fields


def after(c, words, ui=0, clocks=40, **k):
    """Runs it from a reset of the levels and flags until HALT; lanes that are low then"""
    c.engine(words, **k)
    c.put(0x0F, 15)
    c.put(R.E_FLAGS, 0x20F)
    c.ui = ui
    c.go(1)
    c.clock(clocks)
    assert not c.reg(R.E_CTRL) & 1, "it never halts"
    return 15 ^ c.reg(R.E_LANES)


@says(A, "PC ({6} b, the low {5} address the engine's own {32}-word store, with start/wrap registers), X and Y ({8} b counters), TSR and RSR ({16} b shift registers with bit counters), a "
         "{16.8} fractional clock divider producing a `tick`, {4} lanes, flags (reflex, collision, error, irq).")
def test_state(pc, low, store, count, shift, divider, lanes):
    c = Chip()
    assert 1 << low == store
    # PC: a program of NOPs without a wrap runs through 64 places and repeats the store; word 5 changes a level
    prog = assemble("\n".join("set l0=0" if i == 5 else "set l0=1" for i in range(32))).words
    c.engine(prog)
    c.put(R.E_WRAP, 0xFFFF)
    top = c.reg(R.E_WRAP) & 255
    assert top == (1 << pc) - 1
    c.put(R.E_WRAP, top)
    c.go(1)
    assert set(gaps(c.see(400))) == {1, store - 1}
    seen = {c.reg(R.E_PC) & 255 for _ in range(200)}
    assert max(seen) >= store and max(seen) < 1 << pc
    c.go(0x10)
    c.engine(assemble("a: set l0=0\nset l0=1\nnop\n.wrap").words, start=1, wrap=1 << 8 | 2)           # start and wrap
    c.go(1)
    c.clock(20)
    assert c.reg(R.E_LANES) == 15 and c.reg(R.E_PC) & 63 in (1, 2)
    # X and Y count from 255
    c.go(0x10)
    for r, off in (("x", R.E_PC), ("y", R.E_YCNT)):
        c.engine(assemble(f"ld {r} 255\nset l0=0\na: jmp {r}-- a\nset l0=1\nb: jmp b").words)
        c.put(0x0F, 15)
        assert set(gaps(c.watched(900))) == {2 ** count + 1} and c.reg(off) >> 8 == 0                   # the mark, and a pass for each value of the counter
        c.go(0x10)
    # TSR and RSR: 16 bits, and the counters
    c.engine(assemble("pull block\nld x 15\na: out l1 tsr\njmp !txempty b\nset l2=0\nhalt\nb: jmp x-- a\nhalt").words)
    c.put(0x0F, 15)
    c.put(R.E_TXFIFO, 0xFFFF)
    c.go(1)
    c.clock(100)
    assert c.reg(R.E_LANES) & 4 == 0 and c.reg(R.E_PC) >> 8 == 15 - (shift - 1)
    c.engine(assemble("\n".join(["in l0"] * 20 + ["push", "halt"])).words)
    c.ui = 1
    c.go(1)
    c.clock(100)
    assert c.reg(R.E_RXFIFO) == 2 ** shift - 1
    # divider: 16 bits of clocks and 8 of a fraction
    whole, part = str(divider).split(".")
    c.engine(assemble("set l0=0\nset l0=1").words, div=(1 << int(whole)) - 1, wrap=1)
    c.go(1)
    assert set(gaps(c.see(5 << int(whole)))) == {(1 << int(whole)) - 1}
    c.go(0x10)
    c.engine(assemble("set l0=0\nset l0=1").words, div=2, frac=1, wrap=1)
    c.go(1)
    w = gaps(c.see(6 << int(part)))
    long = [i for i, g in enumerate(w) if g == 3]
    assert set(w) == {2, 3} and {b - a for a, b in zip(long, long[1:])} == {1 << int(part)}
    c.go(0x10)
    # lanes and flags
    c.put(R.E_LANECFG, 0xFFFF)
    assert bin(c.reg(R.E_LANECFG)).count("1") == 4 * lanes
    c.engine(assemble("in l0\nin l1\npush\npush\npush\npush\npush\nirq\nhalt").words, lanes=R.lane_cfg({0: {"od"}}))
    c.write(R.eng(0, R.E_REFLEX), R.reflex(1, 0, 0, 0))
    c.put(R.E_FLAGS, 0x20F)
    c.put(0x0F, 15)
    c.ui = 0
    c.go(1)
    c.clock(60)
    assert c.reg(R.E_FLAGS) == 15, c.reg(R.E_FLAGS)


@says(A, "An instruction that does not wait takes exactly `{1} + dly` ticks, so wire timing is exact and readable from the listing. JMP and LD have no dly and take {1} tick. In Manchester mode "
         "OUT and IN through the coder take `{1} + dly` ticks for each half of the bit, and a stuffed bit adds its own time ({4.2}).")
def test_ticks(one, short, half, section):
    assert section == 4.2
    c = Chip()
    for div in (1, 3):
        for text in ("set l1=0", "out l1 0", "out l1 1", "out l1 reflex", "out l1 tsr", "in l1", "in l1 dec crc", "nop", "irq", "clr err", "crcinit tx", "mode", "pull", "push", "jmp a", "ld x 5"):
            for d in (0, 1, 7):
                if text[:3] in ("jmp", "ld ") and d:
                    continue                                                                        # they have no dly
                c.engine(assemble(f"set l0=0\n{text} [{d}]\na: set l0=1".replace(" [0]", "")).words, div=div, wrap=2)
                c.go(1)
                assert set(gaps(c.see(40 * div))) == {div, div * ((short if text[:3] in ("jmp", "ld ") else one) + d + 1)} and c.go(0x10) is None, (text, d)
    # Manchester: this long for each half
    for text in ("out l1 tsr", "in l1 dec"):
        for d in (0, 3):
            c.engine(assemble(f"set l0=0\n{text} [{d}]\nset l0=1").words, wrap=2, code=R.code_cfg(tx="manchester", rx="manchester"))
            c.go(1)
            assert max(gaps(c.see(60))) == 2 * (half + d) + 1
            c.go(0x10)


@says(A, "WAIT polls its condition every clock (not every tick), so edge latency is {2} clocks of input sync, independent of the divider.")
def test_wait_is_quick(sync):
    c = Chip()
    for div in (1, 7, 1000):
        for source, kind, a, b in ((0, "rise", 0, 1), (0, "fall", 1, 0), (0, "high", 0, 1), (0, "low", 1, 0)):
            c.engine(assemble(f"set l0=1\nwait {kind} l0 side 0\nhalt").words, div=div, inputs=[R.ui(0), 31, 31, 31])
            c.ui = a
            c.go(1)
            c.clock(2 * div + 50)
            w = c.see(12, ui=lambda t: b if t >= 3 else a)
            assert [t for t, _ in when(w)] == [3 + sync], (div, kind)                              # the change is in the pins before clock 3; clocks 3 and 4 take it in, clock 5 shows it
            c.clock(2 * div)


@says(A, "``` [{15}:{13}] op | [{12}:{11}] ss | [{10}:{8}] dly | [{7}:{0}] arg (WAIT, OUT, IN, SET, CTL)",
      "`ss` is side-set on the configured side-set lane: {00} none, {01} drive 0, {10} drive 1, {11} toggle.".replace("drive 0", "drive {0}").replace("drive 1", "drive {1}"),
      "`dly` adds {0}..{7} ticks.",
      "| {4} | SET | [{7}:{4}] lane mask, [{3}:{0}] values | set several lanes at once (e.g. USB SE0) |")
def test_set_side_delay(o1, o0, s1, s0, d1, d0, a1, a0, none, low, v0, high, v1, toggle, dmin, dmax, op, m1, m0, l1, l0):
    next_to_each_other((o1, o0), (s1, s0), (d1, d0), (a1, a0))
    next_to_each_other((m1, m0), (l1, l0))
    assert (o1, a0, m1, l0) == (15, 0, a1, 0)
    codes = [int(f"{x}", 2) for x in (none, low, high, toggle)]
    assert sorted(codes) == [0, 1, 2, 3]
    c = Chip()

    def one(mask, values, ss=0, d=0):
        return word((op, o1, o0), (ss, s1, s0), (d, d1, d0), (mask, m1, m0), (values, l1, l0))
    for mask in range(16):
        for values in (0, 5, 10, 15):
            assert after(c, [one(15, 6), one(mask, values), HALT]) == 15 ^ (6 & ~mask | values & mask)
    for lane in range(4):
        for ss, want in zip(codes, (lambda old: old, lambda old: v0, lambda old: v1, lambda old: 1 - old)):
            for old in (0, 1):
                got = 15 ^ after(c, [one(15, 15 * old), one(0, 0, ss), HALT], ss=lane)
                assert got == 15 * old ^ (old ^ want(old)) << lane
    for d in range(dmin, dmax + 1):
        c.engine([one(1, 0, 0, d), one(1, 1)], wrap=1)
        c.go(1)
        assert set(gaps(c.see(60))) == ({1, 1 + d})
        c.go(0x10)
    assert (dmin, dmax) == (0, (2 << d1 - d0) - 1)


@says(A, "[{15}:{13}] op | [{12}:{8}] cond | [{7}:{6}] lane | [{5}:{0}] target (JMP)",
      "| {0} | JMP cond, lane, target | cond[{4}] invert, cond[{3}:{0}]: {0} always, {1} X!={0} (post-dec), {2} Y!={0} (post-dec), {3} lane pin high, {4} reflex hit, {5} collision, "
      "{6} TX data available, {7} RX FIFO not full, {8} error, {9} TSR empty, {10} doorbell (from byte-engine) | branch |")
def test_jmp(o1, o0, c1, c0, l1, l0, t1, t0, op, inv, k1, k0, always, x, zero, y, zero2, pin, reflex, coll, avail, space, error, empty, bell):
    next_to_each_other((o1, o0), (c1, c0), (l1, l0), (t1, t0))
    next_to_each_other((inv, inv), (k1, k0))
    assert (o1, t0, k0, inv, zero, zero2) == (15, 0, 0, c1 - c0, 0, 0)
    c = Chip()

    def jump(cond, target, lane=0, invert=0):
        return word((op, o1, o0), (invert, c0 + inv, c0 + inv), (cond, c0 + k1, c0 + k0), (lane, l1, l0), (target, t1, t0))

    def taken(cond, before="", ui=0, lane=0, pre=lambda: None, **k):
        """Is it taken, and not when it is turned round?"""
        out = []
        for invert in (0, 1):
            start = assemble(before).words if before else []
            n = len(start)
            c.engine(start + [jump(cond, n + 3, lane, invert), *assemble("set l3=0\nhalt\nset l2=0\nhalt").words], **k)
            c.put(0x0F, 15)
            c.put(R.E_FLAGS, 0x20F)
            pre()
            c.ui = ui
            c.go(1)
            c.clock(80)
            assert not c.reg(R.E_CTRL) & 1
            out.append({4: 0, 8: 1}[c.reg(R.E_LANES) & 12])
            while c.reg(R.E_STATUS) & 32:
                c.reg(R.E_RXFIFO)
        assert out[0] != out[1]
        return out[0] == 1
    yes, no = taken, lambda *a, **k: not taken(*a, **k)
    # (lane 2 is let down when the jump was taken: levels & 12 == 8)
    assert yes(always)
    for r, name in ((x, "x"), (y, "y")):
        assert no(r, f"ld {name} 0") and yes(r, f"ld {name} 1") and yes(r, f"ld {name} 255")
        c.engine([*assemble(f"ld {name} 5\nset l0=0").words, jump(r, 2), *assemble("set l0=1\nhalt").words])
        c.put(0x0F, 15)
        c.go(1)
        c.clock(40)
        assert (c.reg(R.E_PC) if name == "x" else c.reg(R.E_YCNT)) >> 8 == 0                      # it counted down to 0 and stayed there
    for lane in range(4):
        assert yes(pin, lane=lane, ui=1 << lane) and no(pin, lane=lane, ui=15 ^ 1 << lane)
    c.write(R.eng(0, R.E_REFLEX), R.reflex(1, 1, 1, 0))
    assert yes(reflex, "in l0", ui=1, lane=1) and no(reflex, "in l0", ui=0)
    od = R.lane_cfg({0: {"od"}, 2: {"oe"}, 3: {"oe"}})
    assert yes(coll, "set l0=1\nin l0", ui=0, lanes=od) and no(coll, "set l0=1\nin l0", ui=1, lanes=od) and no(coll, "set l0=0\nin l0", ui=0, lanes=od)
    assert no(avail) and yes(avail, pre=lambda: c.put(R.E_TXFIFO, 1)) and yes(avail, "pull")       # (two words are waiting from the two runs: the second is taken here)
    c = Chip()
    assert yes(space, "push\npush\npush") and no(space, "push\npush\npush\npush")
    assert no(error) and yes(error, "push\npush\npush\npush\npush")
    fill = lambda: c.put(R.E_TXFIFO, 1)
    assert yes(empty) and no(empty, "pull", pre=fill) and no(empty, "pull\nout l0 tsr", pre=fill)
    assert yes(empty, "pull\nout l0 tsr\nout l0 tsr\nout l0 tsr", pre=fill, shift=R.shift_cfg(tx_bits=3, autopull=False))
    assert no(bell) and yes(bell, pre=lambda: c.put(R.E_FLAGS, 0x100))


@says(A, "| {1} | WAIT | [{7}] pol, [{6}] resync, [{5}:{4}] lane, [{3}:{0}] src: {0} pin level, {1} pin edge (pol {1} rise, {0} fall), {2} TX data available, {3} doorbell, {4} reflex hit | "
         "stall until true; `resync` restarts the tick: the next one comes a whole tick later, or half a tick in half mode (4.5) |".replace("(4.5)", "({4.5})"))
def test_wait(op, pol, res, l1, l0, s1, s0, level, edge, up, down, avail, bell, reflex, section):
    next_to_each_other((7, pol), (res, res), (l1, l0), (s1, s0)) if pol == 7 else (_ for _ in ()).throw(AssertionError(pol))
    assert s0 == 0 and section == 4.5
    c = Chip()
    wait = lambda src, p=0, lane=0, resync=0: word((op, 15, 13), (p, pol, pol), (resync, res, res), (lane, l1, l0), (src, s1, s0))

    def waits(w, first, then, pre=None, act=None, **k):
        """It waits with the inputs `first` and goes on when they are `then` (or after act())"""
        c.engine([*assemble("set l0=1").words, w, *assemble("set l0=0\nhalt").words], **k)
        c.put(0x0F, 15)
        c.put(R.E_FLAGS, 0x20F)
        c.ui = first
        c.clock(5)
        c.go(1)
        if pre:
            pre()
        c.clock(30)
        assert c.reg(R.E_CTRL) & 1, "it didn't wait"
        c.ui = then
        if act:
            act()
        c.clock(30)
        done = not c.reg(R.E_CTRL) & 1
        c.go(0x10)
        return done
    for lane in range(4):
        me, others = 1 << lane, 15 ^ 1 << lane
        assert waits(wait(level, 1, lane), others, me) and not waits(wait(level, 1, lane), 0, others)
        assert waits(wait(level, 0, lane), me, others) and not waits(wait(level, 0, lane), 15, me)
        assert waits(wait(edge, up, lane), 0, me) and not waits(wait(edge, up, lane), 15, others)
        assert waits(wait(edge, down, lane), 15, others) and not waits(wait(edge, down, lane), 0, me)
    for lane, v in ((0, 1), (2, 0)):                                # a level that is there already doesn't stop it
        c.engine([*assemble("set l0=0").words, wait(level, v, lane), HALT])
        c.ui = v << lane
        c.clock(5)
        c.go(1)
        c.clock(20)
        assert not c.reg(R.E_CTRL) & 1
    assert waits(wait(avail, 1), 0, 0, act=lambda: c.put(R.E_TXFIFO, 1))
    assert waits(wait(bell, 1), 0, 0, act=lambda: c.put(R.E_FLAGS, 0x100)) and not waits(wait(bell, 1), 0, 15)
    c.write(R.eng(0, R.E_REFLEX), R.reflex(1, 1, 1, 0))
    c.engine([*assemble("in l0").words, wait(reflex, 1), *assemble("set l0=0\nhalt").words])
    for v in (0, 1):
        c.put(0x0F, 15)
        c.put(R.E_FLAGS, 0x20F)
        c.ui = v
        c.go(0x10)
        c.go(1)
        c.clock(30)
        assert (c.reg(R.E_LANES) & 1 == 0) == v
    # restarting the tick: from the wait to the next change a whole tick, half a one, or whatever was left
    for half in (0, 1):
        for div in (20, 31):
            for at in (3, 8, 17):
                c.engine([*assemble("set l0=1").words, wait(level, 1, 0, 1) | 1 << 11, *assemble("set l0=1\nhalt").words], div=div, ss=R.SS_DPLL_HALF * half)
                c.ui = 0
                c.go(1)
                c.clock(100 + at)
                w = when(c.see(100, ui=lambda t: 1))
                assert w[1][0] - w[0][0] == (div // 2 if half else div)


@says(A, "| {2} | OUT | [{7}:{6}] lane, [{5}:{4}] src: {0} TSR through TX coder, {1} const {0}, {2} const {1}, {3} reflex (hit ? value : release); [{3}] feed CRC | drive one bit time |")
def test_out(op, l1, l0, s1, s0, tsr, const0, v0, const1, v1, reflex, crc):
    next_to_each_other((l1, l0), (s1, s0), (crc, crc))
    assert l1 == 7
    c = Chip()
    out = lambda lane, src, feed=0: word((op, 15, 13), (lane, l1, l0), (src, s1, s0), (feed, crc, crc))
    for lane in range(4):
        for old in (0, 15):
            start = assemble("set " + " ".join(f"l{i}={old & 1}" for i in range(4))).words
            level = lambda *w: (15 ^ after(c, [*start, *w, HALT])) >> lane & 1
            others = lambda w: (after(c, [*start, w, HALT]) ^ 15 ^ old) & ~(1 << lane)
            assert (level(out(lane, const0)), level(out(lane, const1))) == (v0, v1) and not others(out(lane, const0)) and not others(out(lane, const1))
            for bit in (0, 1):
                c.put(R.E_TXFIFO, bit << 15)
                assert level(*assemble("pull").words, out(lane, tsr)) == bit
                c.put(R.E_TXFIFO, 0xFFFF)
                assert level(*assemble("pull").words, out(lane, const0)) == v0
                assert level(out(lane, reflex)) == 1                                              # no hit: let go
                for i in (0, 1):
                    c.put(R.E_REFLEX + i, R.reflex(1, 0, 0, bit)[i])
                assert level(*assemble("in l0").words, out(lane, reflex)) == bit
                assert level(*assemble("in l0").words, out(lane, const1)) == v1
                c.put(R.E_REFLEX + 1, 0)
    for feed in (0, 1):
        c.write(R.glob(R.CRC0), [15 | 1 << 6, 0x1021, 0, 0xFFFF, 0, 0xFFFF, 0])
        c.put(R.E_TXFIFO, 0x8000)
        after(c, [*assemble("pull").words, out(0, tsr, feed), HALT])
        assert (c.read(R.glob(R.CRC0) + 5) != 0xFFFF) == feed


@says(A, "| {3} | IN | [{7}:{6}] lane, [{5}] through RX decoder, [{4}] feed CRC | sample one bit into RSR, evaluate reflex table |")
def test_in(op, l1, l0, dec, crc):
    next_to_each_other((l1, l0), (dec, dec), (crc, crc))
    assert l1 == 7
    c = Chip()
    sample = lambda lane, d=0, feed=0: word((op, 15, 13), (lane, l1, l0), (d, dec, dec), (feed, crc, crc))
    push = [*assemble("push").words, HALT]
    c.write(R.eng(0, R.E_REFLEX), R.reflex(1, 1, 1, 0))
    for lane in range(4):
        for ui in (0, 1 << lane, 15 ^ 1 << lane):
            after(c, [sample(lane), *push], ui=ui)
            assert (c.reg(R.E_RXFIFO), c.reg(R.E_FLAGS) & 1) == (ui >> lane & 1,) * 2
    after(c, [sample(0), sample(0), *push], ui=1, code=R.code_cfg(rx="nrzi"))
    assert c.reg(R.E_RXFIFO) == 3
    c.ui = 0
    after(c, [sample(0, 1), sample(0, 1), *push], ui=0, code=R.code_cfg(rx="nrzi"))
    assert c.reg(R.E_RXFIFO) in (1, 3)                                                             # NRZI: no change is a 1
    for feed in (0, 1):
        c.write(R.glob(R.CRC0), [15 | 1 << 6 | 1 << 9, 0x1021, 0, 0xFFFF, 0, 0xFFFF, 0])
        after(c, [sample(0, 0, feed), HALT], ui=0)
        assert (c.read(R.glob(R.CRC0) + 5) != 0xFFFF) == feed


@says(A, "[{15}:{13}] op | [{12}] dst | [{11}:{10}] src | [{9}:{8}] {0} | [{7}:{0}] imm (LD)",
      "| {5} | LD | dst X/Y; src {0} imm, {1} RSR[{7}:{0}], {2} RX bit count | load a counter |")
def test_ld(o1, o0, dst, s1, s0, z1, z0, zero, i1, i0, op, imm, rsr, r1, r0, count):
    next_to_each_other((o1, o0), (dst, dst), (s1, s0), (z1, z0), (i1, i0))
    assert (o1, i0, zero, r1, r0) == (15, 0, 0, 7, 0)
    c = Chip()
    ld = lambda y, src, v=0: word((op, o1, o0), (y, dst, dst), (src, s1, s0), (zero, z1, z0), (v, i1, i0))
    counters = lambda: (c.reg(R.E_PC) >> 8, c.reg(R.E_YCNT) >> 8)
    after(c, [ld(0, imm, 0xA5), ld(1, imm, 0x3C), HALT])
    assert counters() == (0xA5, 0x3C)
    bits = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1]
    c.engine([ld(0, imm, len(bits) - 1), *assemble("b: wait rise l1\nin l0\njmp x-- 1").words, ld(0, rsr), ld(1, count), HALT])
    c.go(1)
    for b in bits:
        c.ui = b
        c.clock(6)
        c.ui = b | 2
        c.clock(6)
    c.clock(20)
    want = int("".join(map(str, bits)), 2) & (2 << r1 - r0) - 1
    assert counters() == (want, len(bits))


@says(A, "| {6} | CTL | [{7}:{4}] sub, [{3}:{0}] a | {0} PULL (a{0} block), {1} PUSH (a{0} block), {2} IRQ, {3} CLR flags (a: reflex, coll, err, rx: the bits, the count and the run of equal bits of a word that has begun), {4} CRC init (a{0} tx, a{1} rx), "
         "{5} MODE (a{0} tx stuff, a{1} rx destuff), {6} HALT, {7} NOP | | {7} | (reserved, NOP) | | |".replace("a{0}", "a0").replace("a{1}", "a1"))
def test_ctl(op, s1, s0, a1, a0, pull, push, irq, clr, init, mode, halt, nop, reserved):
    next_to_each_other((s1, s0), (a1, a0))
    assert (s1, a0) == (7, 0)
    c = Chip()
    ctl = lambda sub, a=0: word((op, 15, 13), (sub, s1, s0), (a, a1, a0))
    end = ctl(halt)
    low = assemble("set l0=0").words[0]

    def passes(words, **k):
        """Does it get to its end by itself?"""
        c.engine([*words, low, end], **k)
        c.put(0x0F, 15)
        c.go(1)
        c.clock(40)
        done = not c.reg(R.E_CTRL) & 1
        assert done == (c.reg(R.E_LANES) == 14)
        c.go(0x10)
        return done
    assert passes([]) and passes([ctl(pull)]) and not passes([ctl(pull, 1)]) and passes([ctl(nop)]) and all(passes([word((reserved, 15, 13)) | a]) for a in (0, 0x60, 0xE7))
    c.put(R.E_TXFIFO, 0x8001)
    assert passes([ctl(pull, 1)]) and c.reg(R.E_TXFIFO) == 0
    assert passes([ctl(push)] * 4) and not passes([ctl(push, 1)]) and c.reg(R.E_STATUS) >> 11 == 4
    assert not c.reg(R.E_FLAGS) & 4 and passes([ctl(push)]) and c.reg(R.E_FLAGS) == 4               # the word is lost, and ERROR says so
    assert passes([ctl(irq)]) and c.reg(R.E_FLAGS) == 12
    # flags: set all, clear each
    c.write(R.eng(0, R.E_REFLEX), R.reflex(1, 0, 0, 0))
    for a, left in ((1, 14), (2, 13), (4, 11), (8, 15), (15, 8), (0, 15)):
        c.ui = 0
        assert passes([*assemble("in l0\nirq\npush\nin l0\nin l0").words, ctl(clr, a)], lanes=R.lane_cfg({0: {"od"}}))
        assert c.reg(R.E_FLAGS) == left and (c.reg(R.E_YCNT) & 31 == 0) == bool(a & 8)
    while c.reg(R.E_STATUS) >> 11:
        c.reg(R.E_RXFIFO)
    for a, left in ((0, 6), (8, 0)):                                # rx: bits of a word that has begun
        c.ui = 1
        assert passes([*assemble("clr rx\nin l0\nin l0").words, ctl(clr, a), *assemble("in l1\npush").words])
        assert c.reg(R.E_RXFIFO) == left
    for between, word_ in (("nop", 0b1111), ("clr rx", 0b10)):     # a 0 after three ones is a stuffed bit, if they are three
        c.play([1, 1, 1, 1, 0, 1], 20, ["in l0 dec", "in l0 dec", between, "in l0 dec", "in l0 dec", "push"], code=R.code_cfg(rx_destuff=True, stuff_n=3, ones_only=True),
               shift=R.shift_cfg(rx_bits=0, rx_lsb=False))
        assert c.reg(R.E_RXFIFO) == word_, between
    for a in range(4):
        for tap in (0, 1):
            c.write(R.glob(R.CRC0), [15 | 1 << 6 | tap << 9, 0x1021, 0, 0x1234, 0, 0, 0])
            assert passes([ctl(init, a)]) and (c.read(R.glob(R.CRC0) + 5) == 0x1234) == bool(a >> tap & 1)
        c.put(R.E_CODE, 0)
        assert passes([ctl(mode, a)]) and c.reg(R.E_CODE) >> 8 & 3 == a


@says(A, "An OUT or PULL that waits for data repeats its side-set on every tick, so do not toggle there.")
def test_side_set_repeats():
    c = Chip()
    for text, shift in (("pull block side ~", 0), ("out l1 tsr side ~", R.shift_cfg(autopull=True))):
        c.engine(assemble(text).words, div=5, wrap=0, shift=shift)
        c.go(1)
        assert set(gaps(c.see(200))) == {5}
        c.go(0x10)


@says(A, "DIV_INT {0} counts as {1}. A start begins at START on the next clock, whatever delay or tick was under way, also when the engine is running. It forgets the bits that were left in TSR and "
         "RSR, the run of equal bits and how long a stuffed bit lasts ({4.2}); X, Y, queues, lane levels and flags stay.")
def test_start(zero, one, section):
    assert section == 4.2                                           # test_length_of_a_stuffed_bit starts one loop after the other
    c = Chip()
    for div in (zero, one):
        c.engine(assemble("set l0=0\nset l0=1").words, wrap=1, div=div)
        c.go(1)
        assert set(gaps(c.see(20))) == {1}
        c.go(0x10)
    # stopped, or running, in the middle of a long delay or a long tick: as quick as the first start
    first = {}
    for running in (None, False, True):
        for text, div in (("nop [7]\njmp 0\nset l0=0\nset l0=1\nhalt", 60000), ("nop [7]\njmp 0\nset l0=0\nset l0=1\nhalt", 7000)):
            c.engine(assemble(text.replace("jmp 0", "jmp a").replace("nop", "a: nop")).words, div=div)
            c.put(0x0F, 15)
            if running is not None:
                c.go(1)
                c.clock(333)
                if not running:
                    c.go(0x10)
            c.put(R.E_START, 2)
            c.put(R.E_DIV_INT, 50)                                  # from the next tick on; the one under way is a long one
            out = c.watched(200)
            assert not c.reg(R.E_CTRL) & 1
            assert first.setdefault("", when(out)) == when(out) and [b for _, b in when(out)] == [0, 1]
            c.put(R.E_START, 0)
    # left behind: 13 bits of a word to send, 3 of one received, 3 ones in a row of a stuffer of 4, X and Y, a level, a flag, a queue
    code = R.code_cfg(stuff_n=4, ones_only=True, tx_stuff=True)
    shift = R.shift_cfg(tx_bits=0, tx_lsb=False)
    c.engine(assemble("ld x 5\nld y 6\npull\nout l1 tsr [1]\nout l1 tsr [1]\nout l1 tsr [1]\nin l0\nin l0\nin l0\nset l2=0\nirq\nhalt\n"
                      "b: jmp !txempty c\nset l3=0\nc: pull\nout l0 tsr\nout l0 tsr\nset l0=0\npush\nhalt").words, code=code, shift=shift)
    c.put(0x0F, 15)
    c.put(R.E_FLAGS, 0x20F)
    for w in (0xE000, 0xC000, 0x7777):
        c.put(R.E_TXFIFO, w)
    c.ui = 1
    c.go(1)
    c.clock(60)
    assert c.reg(R.E_PC) >> 8 == 5 and c.reg(R.E_YCNT) & 31 == 3 and c.reg(R.E_STATUS) >> 8 & 7 == 2
    c.put(R.E_START, 12)
    out = c.watched(60)
    assert c.reg(R.E_PC) >> 8 == 5 and c.reg(R.E_YCNT) >> 8 == 6 and c.reg(R.E_LANES) == 0b0010 and c.reg(R.E_FLAGS) == 8
    assert c.reg(R.E_STATUS) >> 8 & 7 == 1 and c.reg(R.E_RXFIFO) == 0
    assert [t for t, _ in when(out)] and when(out, 0)[0][0] - when(out, 3)[0][0] == 4               # pull and two ones, no stuffed bit between them


leave(A, "## 4. Bit-engine (x4) State per engine:", "a title; test_two_planes counts them")
leave(A, "### 4.1 Encoding (16 bits)", "a title")
leave(A, "| op | name | arg | meaning | |---|---|---|---|", "the head of a table")
