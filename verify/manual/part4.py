"""docs/architecture.md, sections 5 to 9: queues, checksums, byte-engine, host port, memory map"""

import os
import random
import sys

from bench import Chip, R, when
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byteasm
from quotes import leave, says

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../computer"))
import talk  # noqa: E402

A, I = "architecture", "info"
MASK = 0xFFFF
IRQ = 6                                                             # uo[6], port 0xB2


def ports(name):
    return R.glob(getattr(R, name)) & 0xFF


# ---------------------------------------------------------------- 5


@says(A, "- Per engine: TX FIFO and RX FIFO, {4} x {16} b each.")
def test_queues(deep, wide):
    c = Chip()
    for e in range(4):
        c.engine(assemble("a: pull block\nout l0 tsr\nout l1 tsr").words, e)
        words = [(1 << wide) - 1 - i - 16 * e for i in range(deep + 2)]
        for i, w in enumerate(words):
            c.put(R.E_TXFIFO, w, e)
            assert c.reg(R.E_STATUS, e) >> 8 & 7 == min(i + 1, deep)
        # what the engine receives: more words than there is room for
        c.engine(assemble("ld y " + str(deep) + "\na: in l0\npush\njmp y-- a\nhalt").words, e)
        c.ui = 1
        c.go(1 << e)
        c.clock(60)
        assert c.reg(R.E_STATUS, e) >> 11 & 7 == deep and [c.reg(R.E_RXFIFO, e) for _ in range(deep)] == [1] * deep, c.reg(R.E_STATUS, e)
    # all bits, in order
    for e in range(4):
        c = Chip()
        words = [1 << wide - 1 | 1, 0xA5C3, 0x7FFE, 0x1234][:deep]
        body = "\n".join(["a: pull block"] + ["ld x 15", "b: out l0 tsr [1]", "jmp x-- b", "jmp a"])
        c.engine(assemble(body).words, e, shift=R.shift_cfg(tx_bits=0, tx_lsb=False))
        for w in words:
            c.put(R.E_TXFIFO, w, e)
        c.write(R.glob(R.G_PINSEL) + 8, [R.pinsel(e, 0)])
        c.put(0x0F, 15, e)
        w = c.watched(400, 1 << e)
        # every word: pull, ld, 16 times (out, a tick more, jmp), jmp: 1 + 1 + 48 + 1 ticks
        t0 = when(w)[0][0] - 3                                      # 0x8001 begins with a 1 on a wire at rest: the first change is its second bit
        assert [sum((w[t0 + 51 * k + 3 * i + 1] & 1) << (15 - i) for i in range(16)) for k in range(len(words))] == words


def crc(bits, width, poly, value, reflected):
    top = width - 1
    for b in bits:
        if reflected:
            value = value >> 1 ^ poly * ((value ^ b) & 1)
        else:
            value = (value << 1 ^ poly * (value >> top ^ b)) & (1 << width) - 1
    return value


def halves(v):
    return [v & MASK, v >> 16]


@says(A, "- Two CRC/LFSR units: polynomial up to {32} b, width {1}..{32}, init, reflected or not (then the polynomial is written reflected as well). Each attaches to one engine's TX or RX tap and "
         "updates once per data bit (after destuffing, before stuffing). The tap is registered, so the value follows the engine by one clock. The byte-engine can also feed bytes (one bit per "
         "clock, {8} clocks per byte) and read or seed the value. As an LFSR it serves PRBS and scramblers.")
def test_checksums(longest, least, most, clocks):
    assert longest == most and most - least == 31                   # five bits of the register
    c, r = Chip(), random.Random(7)
    for unit in (R.CRC0, R.CRC1):
        for width in range(least, most + 1):
            for reflected in (0, 1):
                full = (1 << width) - 1
                poly, init, seed, data = r.getrandbits(width) | 1, r.getrandbits(width), r.getrandbits(width), r.getrandbits(8)
                c.write(R.glob(unit), [width - 1 | reflected << 5 | 1 << 6, *halves(poly), *halves(init), *halves(seed)])
                c.write(R.glob(unit) + 7, [data])
                bits = [data >> i & 1 for i in range(7, -1, -1)]
                want = crc(bits, width, poly, seed, reflected)
                assert c.read(R.glob(unit) + 5) | c.read(R.glob(unit) + 6) << 16 == want & full, (width, reflected)
                # init, and an engine's bits
                word = r.getrandbits(16)
                c.engine(assemble("crcinit tx\npull\nld x 15\na: out l0 tsr crc\njmp x-- a\nhalt").words, shift=R.shift_cfg(tx_bits=0, tx_lsb=False))
                c.put(R.E_TXFIFO, word)
                c.go(1)
                c.clock(50)
                assert c.read(R.glob(unit) + 5) | c.read(R.glob(unit) + 6) << 16 == crc([word >> i & 1 for i in range(15, -1, -1)], width, poly, init, reflected)
    # as a pseudo-random sequence: PRBS7, 127 steps until it comes back
    poly, v, n = 0x03, 1, 0
    while n == 0 or v != 1:
        v, n = crc([0], 7, poly, v, 0), n + 1
    c.write(R.glob(R.CRC0), [6, poly, 0, 0, 0, 1, 0])
    seen = [1]
    for _ in range(n):
        c.write(R.glob(R.CRC0) + 7, [0])
        seen.append(c.read(R.glob(R.CRC0) + 5))
    assert n == 127 and sorted(seen[:-1]) == list(range(1, 128)) and seen[-1] == 1
    # the byte-engine feeds; the first read that finds the unit at rest comes `clocks` clocks after the write
    p = ports("CRC0")
    for wait in range(0, 4):
        text = f"ldi r1, 5\nout r1, {p + 7}\n" + "nop\n" * wait + f"in r3, {p}\nli r2, 256\nst r3, [r2+0]\nin r3, {p + 5}\nst r3, [r2+1]\nhalt"
        c.write(R.glob(R.CRC0), [15, 0x1021, 0, 0, 0, MASK, 0])
        m = c.byte(byteasm(text)[0])
        # from the bus access of the OUT to that of the IN: 1 + 5 for each NOP + the way of the IN, 4: 6 clocks and 5 more for each NOP
        assert m[0] >> 15 == (6 + 5 * wait < clocks), (wait, m[0])
        bits = [5 >> i & 1 for i in range(7, -1, -1)]
        assert m[1] == crc(bits, 16, 0x1021, MASK, 0)
    # and the value itself, 5 clocks after the write: 5 of the 8 bits are in, one per clock
    c.write(R.glob(R.CRC0), [15, 0x1021, 0, 0, 0, MASK, 0])
    m = c.byte(byteasm(f"ldi r1, 5\nout r1, {p + 7}\nin r3, {p + 5}\nli r2, 256\nst r3, [r2+0]\nhalt")[0])
    done = [k for k in range(9) if crc(bits[:k], 16, 0x1021, MASK, 0) == m[0]]
    assert done == [5] and clocks == 8 * 5 / done[0]
    c.write(R.glob(R.CRC0), [15 | 1 << 6, 0x1021, 0, 0, 0, MASK, 0])
    # one clock after the engine: the same read at the same moment, of the lane and of the checksum. How late may the bit come?
    late = {}
    for port in (ports("CRC0") + 5, R.E_LANES):
        for pause in range(1, 30):
            c.write(R.glob(R.CRC0) + 5, [MASK])
            c.engine(assemble("set l0=0").words + assemble("nop\nout l0 1 crc\nhalt").words, div=1)
            ticks = [f"nop [{min(7, pause - 1 - k)}]" for k in range(0, pause, 8)]
            c.engine(assemble("\n".join(["pull", *ticks, "out l0 tsr crc", "halt"])).words, shift=R.shift_cfg(tx_bits=0, tx_lsb=False))
            c.put(R.E_TXFIFO, 0)
            c.put(0x0F, 15)
            c.write(0, byteasm(f"nop\nnop\nin r1, {port}\nli r2, 256\nst r1, [r2+0]\nhalt")[0])
            c.go(0x400)
            c.go(0x101)
            c.clock(80)
            if c.read(256) in (MASK, 15):
                late[port] = pause                                  # not there yet
                break
    assert late[R.E_LANES] - late[ports("CRC0") + 5] == 1, late


@says(A, "Two OUTs in a row are only {6} clocks apart, too soon for two bytes: the value is then wrong and nothing says so. Any {1} instruction between them is enough.")
def test_two_bytes_for_the_checksum(apart, enough):
    def crc(data):
        v = 0xFFFF
        for x in data:
            for i in range(7, -1, -1):
                v = (v << 1 ^ 0x1021 * (v >> 15 ^ x >> i & 1)) & 0xFFFF
        return v
    right = {}
    for unit in (0x90, 0xA0):
        for between in (0, enough - 1, enough, enough + 1):
            for plain in ("add r4, r4", "ldi r4, 7", "mov r4, r1"):
                for a, b in ((0x35, 0xC1), (0xFF, 0x01), (0x80, 0x7E)):
                    c = Chip()
                    c.write(R.glob(unit), [15, 0x1021, 0, 0xFFFF, 0, 0xFFFF, 0])
                    c.byte(byteasm(f"ldi r1, {a}\nldi r2, {b}\nout r1, {unit + 7}\n" + f"{plain}\n" * between + f"out r2, {unit + 7}\nhalt")[0])
                    right.setdefault(between, set()).add(c.read(R.glob(unit + 5)) == crc((a, b)))
    assert right == {0: {False}, enough - 1: {False}, enough: {True}, enough + 1: {True}} and apart < 8



@says(A, "The second can also search for a flipped bit, one place per clock (`verify/mend`).")
def test_search():
    c = Chip()
    width, poly = 16, 0x1021
    for place in (1, 2, 30, 1000):
        after = crc([0] * place, width, poly, 1, 0)                 # what a flip `place` steps before the end does to the checksum
        for unit, finds in ((R.CRC1, True), (R.CRC0, False)):
            c.write(R.glob(unit), [15 | 1 << 11, poly, 0, after, 0, 1, 0])
            c.write(R.glob(unit) + 7, [2000])
            c.clock(2100)
            assert (c.read(R.glob(unit) + 7) == 2000 - place) == finds, (place, unit)
    c.write(R.glob(R.CRC1), [15 | 1 << 11, poly, 0, 0, 0, 1, 0])     # never found: it is busy for as many clocks as places
    for n, busy in ((60, 0), (2000, 1)):
        c.write(R.glob(R.CRC1) + 7, [n])
        assert c.read(R.glob(R.CRC1) + 7) >> 15 == busy


@says(A, "- Mailbox: host-to-byte-engine and byte-engine-to-host FIFOs ({4} x {16} b) plus host IRQ.")
def test_mailbox(deep, wide):
    c = Chip()
    box, status = R.glob(R.MBOX), R.glob(R.MBOX) + 1
    words = [MASK - i for i in range(deep + 1)]
    assert words[0] == (1 << wide) - 1
    for i, w in enumerate(words):
        c.write(box, [w])
        assert c.read(status) & 7 == min(i + 1, deep)
    p = ports("MBOX")
    n = deep + 1
    c.byte(byteasm("\n".join([f"in r{1 + i}, {p}" for i in range(n)] + [f"out r{1 + i}, {p}" for i in range(n)] + [f"ldi r1, 1\nout r1, {p + 2}\nhalt"]))[0])
    assert c.sim.uo_out >> IRQ & 1 and c.read(status) >> 3 & 7 == deep
    assert [c.read(box) for _ in range(deep)] == words[:deep] and c.read(status) >> 3 & 7 == 0
    c.write(box + 2, [0])
    assert not c.sim.uo_out >> IRQ & 1


# ---------------------------------------------------------------- 6


def word(*parts):
    out = 0
    for v, hi, lo in parts:
        assert 0 <= v < 2 << hi - lo and hi <= 15, (v, hi, lo)
        out |= v << lo
    return out


CHIP = []


def do(words, r1=0, r3=0, at=0, before="", data=None):
    """r1 and r3 after these instructions, and the flags: (r1, r3, zero, negative, carry)"""
    if not CHIP:
        CHIP.append(Chip())
    p, _ = byteasm(f"li r2, 256\nli r3, {r3}\nli r1, {r1}\n{before}")
    end, _ = byteasm("st r1, [r2+8]\nst r3, [r2+9]\nldi r5, 0\nldi r6, 1\nbne z\nldi r5, 1\nz: st r5, [r2+10]\nldi r5, 0\nbpl n\nldi r5, 1\nn: st r5, [r2+11]\nldi r5, 0\nbcc c\nldi r5, 1\n"
                     "c: st r5, [r2+12]\nhalt")
    m = CHIP[0].byte([*p, *words, *end], data=data)
    return tuple(m[8:13])


def signed(v, bits):
    return v - (1 << bits) if v >> bits - 1 & 1 else v


NUMBERS = (0, 1, 2, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFE, 0xFFFF)


@says(A, "| {0} | ALU rd, rs | [{11}:{9}] rd, [{8}:{6}] rs, [{2}:{0}] fn: add sub and or xor shl shr mov |")
def test_alu(op, d1, d0, s1, s0, f1, f0):
    r = random.Random(8)
    fn = (lambda a, b: a + b, lambda a, b: a - b, lambda a, b: a & b, lambda a, b: a | b, lambda a, b: a ^ b, lambda a, b: a << (b & 15), lambda a, b: a >> (b & 15), lambda a, b: b)
    assert (d0, f0) == (s1 + 1, 0) and d1 - d0 == s1 - s0 == f1 - f0 == 2
    for f, g in enumerate(fn):
        for _ in range(12):
            a, b = r.choice((*NUMBERS, r.getrandbits(16))), r.choice((*NUMBERS, r.getrandbits(4), r.getrandbits(16)))
            for carry in (0, 1):
                x = word((op, 15, 12), (1, d1, d0), (3, s1, s0), (f, f1, f0))
                got = do([x], a, b, before=f"ldi r4, {1 - carry}\ncmpi r4, 1")
                v = g(a, b)
                want = v & MASK
                assert got == (want, b, want == 0, want >> 15, v >> 16 & 1 if f < 2 else carry), (f, a, b)


@says(A, "| {1} | ADDI rd, rs, imm6 | [{5}:{0}] imm6, signed |",
      "| {2} | LDI rd, imm8 | rd = imm8 |",
      "| {3} | LUI rd, imm8 | rd[{15}:{8}] = imm8 |",
      "| {12} | CMPI rd, imm8 | flags only |",
      "| {13} | ANDI rd, imm8 | |",
      "| {14} | SHI rd, imm4 | shift by a constant: [{3}:{0}] how far, [{4}] to the right |",
      "ALU, ADDI, CMPI, ANDI, SHI, LD and IN set Z and N. C comes only from ADD, SUB, ADDI and CMPI, and is the borrow after SUB and CMPI. The other instructions leave the flags alone. "
      "An imm8 is a number from {0} to {255}.")
def test_constants(addi, i1, i0, ldi, lui, u1, u0, cmpi, andi, shi, h1, h0, right, least, most):
    r = random.Random(9)
    a16 = lambda: r.choice((*NUMBERS, r.getrandbits(16)))
    assert (i0, h0, right, u1 - u0, least, most) == (0, 0, h1 + 1, 7, 0, 255)
    for i in range(60):
        a, b, carry = a16(), a16(), r.getrandbits(1)
        k = r.choice((least, most, 0x7F, 0x80, 1, r.randrange(least, most + 1)))
        flags = f"ldi r4, {1 - carry}\ncmpi r4, 1"                  # leaves Z = 1 - C... : 0 - 1 borrows, 1 - 1 is zero
        z, n = 1 - carry, carry
        full = lambda op, *f: [word((op, 15, 12), (1, 11, 9), *f)]
        assert do(full(ldi, (k, 7, 0)), a, b, before=flags) == (k, b, z, n, carry)
        assert do(full(lui, (k, 7, 0)), a, b, before=flags) == (k << u0 | a & (1 << u0) - 1, b, z, n, carry)
        v = a - k
        assert do(full(cmpi, (k, 7, 0)), a, b, before=flags) == (a, b, v == 0, v >> 15 & 1, v < 0)
        v = a & k
        assert do(full(andi, (k, 7, 0)), a, b, before=flags) == (v, b, v == 0, 0, carry)
        for side in (0, 1):
            far = r.randrange(0, 2 << h1)
            v = (a >> far if side else a << far) & MASK
            assert do(full(shi, (side, right, right), (far, h1, h0)), a, b, before=flags) == (v, b, v == 0, v >> 15, carry)
        c6 = r.getrandbits(i1 + 1)
        v = b + (signed(c6, i1 + 1) & MASK)
        assert do(full(addi, (3, 8, 6), (c6, i1, i0)), a, b, before=flags) == (v & MASK, b, v & MASK == 0, v >> 15 & 1, v >> 16)


@says(A, "| {4} / {5} | LD / ST rd, [rs+imm6] | SRAM data; [{5}:{0}] imm6, signed |",
      "| {6} / {7} | IN / OUT rd, port8 | CSR bus (FIFOs, CRC, engine config, mailbox, timer) |")
def test_memory_and_ports(ld, st, i1, i0, inp, out):
    r = random.Random(10)
    assert i0 == 0
    for off in (0, 1, 7, 31, 32, 63, 62):
        at = 256 + 4 - signed(off, i1 + 1)
        v = r.choice(NUMBERS)
        got = do([word((ld, 15, 12), (1, 11, 9), (3, 8, 6), (off, i1, i0))], 5, at, data=[0, 1, 2, 3, v], before="cmpi r0, 1")
        assert got == (v, at, v == 0, v >> 15, 1), off
        got = do([word((st, 15, 12), (1, 11, 9), (3, 8, 6), (off, i1, i0)), *byteasm("ld r3, [r2+4]\ncmpi r0, 1")[0]], v, at, data=[0] * 8)
        assert got[:2] == (v, v)
    c = CHIP[0]
    for port in (R.E_WRAP, 0x20 + R.E_DIV_INT, ports("CRC0") + 1, ports("MBOX") + 2, ports("TIMER")):
        v = 1 if port == ports("MBOX") + 2 else 0x1234
        got = do([word((out, 15, 12), (1, 11, 9), (port, 7, 0)), word((inp, 15, 12), (3, 11, 9), (port, 7, 0))], v, before="cmpi r0, 1")
        want = v + 5 if port == ports("TIMER") else v                # it counts: the next access is 6 clocks later, and the write takes one
        assert got[1] == want and got[2:] == (0, 0, 1), (port, got)
        assert port == ports("TIMER") or c.read(0x8000 | port) == v
    c.write(0x80B2, [0])
    c.write(0x8000 + R.E_WRAP, [0])


@says(A, "| {8} | B cond, off8 | [{11}:{8}] cond, from {0}: always eq ne cs cc mi pl, {7} to {15} never; off8 is signed and counts from the next instruction |",
      "| {9} | JAL rd, addr9 | rd = address of the next instruction |",
      "| {10} | JR rs | |")
def test_branches(b, c1, c0, first, never, last, jal, jr):
    assert first == 0 and c1 - c0 == 3
    conds = [lambda z, n, c: True, lambda z, n, c: z, lambda z, n, c: not z, lambda z, n, c: c, lambda z, n, c: not c, lambda z, n, c: n, lambda z, n, c: not n]
    assert never == len(conds) and last == 15
    conds += [lambda z, n, c: False] * (last - never + 1)
    for before, z, n, c in (("cmpi r1, 5", 1, 0, 0), ("cmpi r1, 6", 0, 1, 1), ("cmpi r1, 4", 0, 0, 0), ("li r4, 0xFFFF\naddi r4, r4, 1", 1, 0, 1), ("li r4, 0x8000\nldi r5, 0\nadd r4, r5", 0, 1, 0)):
        for i, f in enumerate(conds):
            got = do([word((b, 15, 12), (i, c1, c0), (1, 7, 0)), *byteasm("ldi r3, 1")[0]], 5, 7, before=before)
            assert got == (5, 7 if f(z, n, c) else 1, z, n, c), (before, i)
    # backwards: ldi r3, 1 is reached by a jump forwards and one back
    fwd, back = word((b, 15, 12), (first, c1, c0), (2, 7, 0)), word((b, 15, 12), (first, c1, c0), (256 - 3, 7, 0))
    assert do([fwd, *byteasm("ldi r3, 1")[0], word((b, 15, 12), (first, c1, c0), (1, 7, 0)), back], 5, 7)[:2] == (5, 1)
    # JAL and JR: `at` is the address of the first of these words, after three li
    at = 6
    assert do([word((jal, 15, 12), (1, 11, 9), (at + 2, 8, 0)), *byteasm("ldi r3, 1")[0]], 5, 7)[:2] == (at + 1, 7)
    assert do([word((jr, 15, 12), (3, 8, 6)), *byteasm("ldi r1, 1")[0]], 5, at + 2)[:2] == (5, at + 2)


@says(A, "| {11} | WAITEV mask8 | sleep until an event: RX data (per engine), TX space (any engine), mailbox, IRQ (any engine: a reflex or `irq`), timer. Bits {0} to {7} in this order |",
      "| {15} | HALT / NOP | [{0}] HALT |")
def test_events_and_halt(op, least, most, end, bit):
    c = Chip()
    engines = range(4)
    fill = lambda: [c.put(R.E_TXFIFO, 0, e) for e in engines for _ in range(4)]
    irq = R.glob(R.MBOX) + 2

    def rings(i, make):
        """Does event i, and only this one, come when make() is called?"""
        for mask, want in ((1 << i, True), (0xFF ^ 1 << i, False)):
            c.write(irq, [0])
            c.write(0, [word((op, 15, 12), (mask, 7, 0)), *byteasm(f"ldi r1, 1\nout r1, {ports('MBOX') + 2}")[0], word((end, 15, 12), (1, bit, bit))])
            fill()
            c.write(R.glob(R.TIMER), [0])
            c.go(0x500)
            c.clock(30)
            assert not c.read(irq), "it doesn't sleep"
            made = make()
            c.clock(20)
            assert c.read(irq) == want, (i, mask)
            assert c.read(R.glob(R.G_CTRL)) >> 8 & 1 == (not want)                                # it has halted, or it still sleeps
            c.go(0x200)
            made()
    todo = []
    for e in engines:
        def receive(e=e):
            c.engine(assemble("push\nhalt").words, e)
            c.go(1 << e)
            return lambda: c.reg(R.E_RXFIFO, e)
        todo.append(receive)

    def space():
        c.engine(assemble("pull\nhalt").words, 2)
        c.go(4)
        return lambda: None

    def mail():
        c.write(R.glob(R.MBOX), [1])
        return lambda: c.byte(byteasm(f"in r1, {ports('MBOX')}\nhalt")[0])

    def ring():
        c.engine(assemble("irq\nhalt").words, 1)
        c.go(2)
        return lambda: c.put(R.E_FLAGS, 0xFF, 1)

    def reflex():
        c.write(R.eng(3, R.E_REFLEX), R.reflex(1, 0, 0, 1, True))
        c.engine(assemble("clr rx\nin l0\nhalt").words, 3)
        c.go(8)
        return lambda: (c.put(R.E_FLAGS, 0xFF, 3), c.put(R.E_REFLEX + 1, 0, 3))

    def time():
        c.write(R.glob(R.TIMER), [0xFFF0])
        return lambda: None
    todo += [space, mail, ring, time]
    assert (least, most) == (0, len(todo) - 1)
    for i, make in enumerate(todo):
        rings(i, make)
    rings(6, reflex)
    m = c.byte([*byteasm("li r2, 256\nldi r1, 9")[0], word((end, 15, 12)), *byteasm("st r1, [r2+0]")[0], word((end, 15, 12), (1, bit, bit)), *byteasm("ldi r1, 8\nst r1, [r2+0]\nhalt")[0]])
    assert m[0] == 9


@says(A, "{16}-bit load/store machine, {8} registers (r0 reads {0}), flags Z C N, multi-cycle ({5} clocks per instruction, {6} for ST and OUT, {8} for LD and IN, so up to {12} MIPS at {60} MHz). "
         "Code and data share one `RM_IHPSG13_1P_512x{16}_c2_bm_bist` SRAM. At {1} Mbit/s it has {480} clocks per byte.")
def test_byte_engine(bits, registers, nothing, plain, store, load, mips, mhz, wide, rate, budget):
    assert wide == bits and mhz / plain == mips and mhz / rate * 8 == budget
    c = Chip()
    # registers: each keeps its own number; r0 stays 0
    n = registers - 1
    m = c.byte(byteasm("\n".join([f"li r{i}, {MASK - i}" for i in range(1, registers)] + ["ldi r0, 7"]
                                 + ["st r1, [r0+31]", "li r1, 256"] + [f"st r{i}, [r1+{i}]" for i in (0, *range(2, registers))] + ["halt"]))[0])
    assert [m[0], *m[2:registers]] == [nothing, *(2 ** bits - 1 - i for i in range(2, registers))] and c.read(31) == 2 ** bits - 1 - 1 and n == 7
    # code and data: a program that writes its own next instruction
    x = byteasm("li r2, 256\nli r1, 0x2103\nst r1, [r0+6]\nnop\nldi r1, 9\nst r1, [r2+0]\nhalt".replace("0x2103", hex(byteasm("ldi r1, 3")[0][0])))[0]
    assert c.byte(x)[0] == 3
    # clocks: from one OUT to the next, with the instruction between them
    p = ports("MBOX") + 2
    dt = {}
    for text in ("", "nop", "add r1, r2", "addi r3, r3, 1", "ldi r3, 1", "lui r3, 1", "b a\na:", "bne a\na:", "beq a\na:", "jal r3, a\na:", "cmpi r3, 1", "andi r3, 1", "shli r3, 1", "ld r3, [r0+0]",
                 "st r3, [r0+40]", f"in r3, {p}", f"out r3, {R.E_WRAP}"):
        c.write(0, byteasm(f"ldi r1, 1\nout r1, {p}\n{text}\nout r0, {p}\nhalt")[0])
        c.go(0x400)
        up = []
        c.every_clock.append(lambda s: up.append(s.uo_out >> IRQ & 1))
        c.go(0x100)
        c.clock(80)
        c.every_clock.clear()
        w = when(up)
        dt[text] = w[1][0] - w[0][0]
    assert dt.pop("") == store
    for text, t in dt.items():
        assert t - store == {"ld": load, "in": load, "st": store, "out": store}.get(text.split()[0], plain), text


@says(A, "After a HALT or a stop, the next start (GCTRL bit {8}) goes on behind the last instruction; bit {10} goes back to address {0} and clears registers and flags.")
def test_start_and_reset(run, back, first):
    c = Chip()
    ctrl = R.glob(R.G_CTRL)
    text = "\n".join(["li r2, 256"] + [f"st r{r}, [r2+{r}]" for r in (3, 4, 5, 6, 7)] + ["bne n", "ldi r1, 1", "st r1, [r2+0]", "n: li r1, 5"] + [f"mov r{r}, r1" for r in (3, 4, 5, 6, 7)]
                     + ["cmpi r1, 5", "halt", "st r7, [r2+8]", "a: b a"])
    code = byteasm(text)[0]
    for _ in range(2):
        c.write(first, code)
        c.write(256, [9] * 10)
        c.write(ctrl, [1 << back | 1 << run])
        c.clock(400)
        m = c.read(256, 9)
        assert m[3:9] == [0] * 5 + [9] and m[0] == 9 and not c.read(ctrl) >> 8 & 1                # all 0, and Z too, although the last run left 5 and Z
        c.write(ctrl, [1 << run])
        c.clock(100)
        assert c.read(264) == 5 and c.read(ctrl) >> 8 & 1
        c.write(ctrl, [0x200])
    # stopped and started 20 times on its way, a loop counts right to the end
    c.write(0, byteasm("li r2, 256\nldi r1, 0\nli r3, 2000\na: addi r1, r1, 3\naddi r3, r3, -1\nbne a\nst r1, [r2+0]\nhalt")[0])
    c.write(ctrl, [1 << back | 1 << run])
    for i in range(20):
        c.clock(i)
        c.write(ctrl, [0x200])
        c.clock(i + 7)
        c.write(ctrl, [1 << run])
    assert c.read(ctrl) >> 8 & 1
    c.clock(30000)
    assert c.read(256) == 6000 and not c.read(ctrl) >> 8 & 1


# ---------------------------------------------------------------- 7


@says(A, "`{0x02} addrH addrL dH dL ...` writes {16}-bit words with auto-increment; `{0x03} addrH addrL dummy` then reads. Only the first word of a read burst has side effects (FIFO pops); later "
         "words are prefetched, so FIFOs are read one word per transaction.")
def test_host_port(write, bits, read):
    c = Chip()
    data = [0xBEEF, 0x0102, 2 ** bits - 1]
    raw = [b for w in data for b in (w >> 8, w & 255)]
    assert len(raw) * 8 == bits * len(data)
    c.transfer([write, 0x01, 0x20, *raw])
    assert c.transfer([read, 0x01, 0x20, 0, *[0] * 6])[4:] == raw
    assert c.transfer([read, 0x01, 0x21, 0, 0, 0])[4:] == raw[2:4]
    c.engine(assemble("ld y 3\na: in l0\npush\njmp y-- a\nhalt").words)
    c.ui = 1
    c.go(1)
    c.clock(40)
    assert c.reg(R.E_STATUS) >> 11 == 4
    c.read(R.eng(0, R.E_RXFIFO))
    assert c.reg(R.E_STATUS) >> 11 == 3
    c.read(R.eng(0, R.E_TXFIFO), 3)                                 # the queue is the second word of this one
    c.read(R.eng(0, R.E_STATUS), 4)
    assert c.reg(R.E_STATUS) >> 11 == 3
    c.read(R.eng(0, R.E_RXFIFO), 3)
    assert c.reg(R.E_STATUS) >> 11 == 2


LIMITS = ("Times the host keeps, in clocks of the chip: SCK low {1.25} and high {1.25} at least; MOSI steady from {0.25} before SCK rises to {1.25} after; "
          "CS_n low {0.25} before the first rise and {1.25} after the last, and high {1.25} between transactions.")


@says(A, LIMITS)
def test_times_that_the_host_keeps(low, high, setup, hold, lead, trail, rest):
    """Edges as close as the sentence allows, never the same way twice, on wires that differ by 0.25 clocks (4 ns)"""
    rules = dict(low=low, high=high, setup=setup, hold=hold, lead=lead, trail=trail, rest=rest)
    assert sum(talk.ragged(rules, s) for s in range(3)) == 0
    for k, less in (("low", .5), ("high", .5), ("setup", .5), ("hold", .5), ("lead", .5), ("trail", .5), ("rest", .5)):
        assert sum(talk.ragged({**rules, k: rules[k] - less}, s) for s in range(3)), k           # it is not much too careful


@says(A, "MISO is right from {3} clocks after SCK fell, plus the way there and back through the pads (up to {20} ns), until {2} clocks after SCK fell again.",
      "So at clk/{8} the host takes MISO when SCK falls again. To take it when SCK rises, use clk/{12}, also with a PIO of the RP2350, which sees its inputs {2} of its clocks late. "
      "A host without such a delay reads right at clk/{10}, too, but only while the pads take no longer than {28} ns.")
def test_when_the_host_takes_miso(late, pads, after, falls, pio, sync, rises, room):
    assert pads == talk.PADS
    period = 20 * talk.T
    right = lambda period, look, delay=pads: talk.table(period, look, delay=delay)[1] == 12     # reading, at 12 phases of the chip's clock
    first, last = late * talk.T + pads, period + after * talk.T
    assert right(period, first) and right(period, last, talk.APART) and right(period, last)     # slow pads keep it longer
    assert not right(period, first - talk.T / 4) and not right(period, last + talk.T / 2, talk.APART)
    assert right(rises * talk.T, rises * talk.T / 2, room) and not right(rises * talk.T, rises * talk.T / 2, room + 8)
    assert right(falls * talk.T, falls * talk.T) and right(rises * talk.T, rises * talk.T / 2) and not right(falls * talk.T, falls * talk.T / 2)
    tick = talk.T / 2                                                                   # RP2350 at 120 MHz, the chip at 60
    assert right(pio * talk.T, pio * talk.T / 2 - sync * tick) and not right(rises * talk.T, rises * talk.T / 2 - sync * tick)


@says(A, "Mode {3} works as well. An SPI block that raises CS_n by itself after every byte, as the one of the RP2350 does in mode {0}, is not understood: use mode {3} or drive CS_n by program.")
def test_spi_blocks(works, not_understood, use):
    assert works == use
    assert talk.table(12 * talk.T, None, mode=works) == (12, 12)
    assert talk.table(12 * talk.T, None, mode=not_understood) == (12, 12)               # it is not the mode
    assert talk.table(12 * talk.T, None, mode=not_understood, frames=8) == (0, 0)       # but CS_n


@says(A, "A transaction that breaks off has written its whole words and does not disturb the next one. A read that breaks off after the address has taken its word out of the FIFO all the same.")
def test_a_transaction_that_breaks_off():
    slow = talk.Computer(**talk.SLOW)
    for cut in range(24 + 3 * 16 + 1):
        w, new = talk.Wire(phase=cut * 1.7, seed=cut), [0x1111, 0x2222, 0x3333]
        w.talk(slow, talk.write(40, [0xAAAA] * 3))
        w.talk(slow, talk.write(40, new), cut=cut)
        n = max(0, cut - 24) // 16
        assert talk.read(w, slow, 40, 3) == new[:n] + [0xAAAA] * (3 - n)
    fill = byteasm("ldi r1, 0x10\nout r1, 0xB0\nldi r1, 0x20\nout r1, 0xB0\nhalt")[0]          # the byte-engine puts two words into the mailbox
    assert ports("MBOX") == 0xB0
    for cut in (0, 8, 23, 24, 30, 47):
        w = talk.Wire(seed=cut)
        w.talk(slow, talk.write(0, fill))
        w.talk(slow, talk.write(R.glob(R.G_CTRL), [0x500]))
        w.talk(slow, [3, R.glob(R.MBOX) >> 8, R.glob(R.MBOX) & 255, 0, 0, 0], cut=cut)
        assert talk.read(w, slow, R.glob(R.MBOX)) == [0x20 if cut >= 24 else 0x10]


@says(A, "Host accesses win arbitration; the byte-engine waits a cycle.")
def test_the_host_comes_first():
    c = Chip()
    p = ports("MBOX") + 2
    c.write(0, byteasm(f"ldi r1, 1\nout r1, {p}\nldi r1, 40\na: addi r1, r1, -1\nbne a\nout r0, {p}\nhalt")[0])

    def lasts(start=None, words=0):
        c.go(0x400)
        up = []
        c.every_clock.append(lambda s: up.append(s.uo_out >> IRQ & 1))
        c.go(0x100)
        if start is not None:
            c.clock(start)
            got = c.read(0x1F0, words)
            assert (got if isinstance(got, list) else [got]) == [0x1111 * i for i in range(words)]                 # and the host has its words, on time
        c.clock(700)
        c.every_clock.clear()
        w = when(up)
        return w[1][0] - w[0][0]
    c.write(0x1F0, [0x1111 * i for i in range(8)])
    alone = lasts()
    waits = {lasts(i, 1) - alone for i in range(20)}
    # a read of one word is two accesses, that of the word and that of the next one, fetched ahead
    assert min(waits) == 0 and 1 in waits and max(waits) <= 2, waits


@says(A, "| {0x0000}-{0x01FF} | byte-engine SRAM | | {0x4000}-{0x407F} | bit-program stores, engine e at {0x4000} + e*{0x20} (read back only while engine e is halted) | "
         "| {0x8000}-{0x80FF} | CSRs (the byte-engine sees the same {256} registers as ports {0x00}-{0xFF}) |")
def test_memory_map(s0, s1, b0, b1, b, step, r0, r1, many, p0, p1):
    c, r = Chip(), random.Random(11)
    assert s1 - s0 + 1 == 512 and b == b0 and b1 - b0 + 1 == 4 * step and r1 - r0 + 1 == many == p1 - p0 + 1
    data = [r.getrandbits(16) for _ in range(s1 - s0 + 1)]
    c.write(s0, data)
    store = [r.getrandbits(16) for _ in range(b1 - b0 + 1)]
    c.write(b0, store)
    assert c.read(s0, len(data)) == data and c.read(b0, len(store)) == store
    halt, on = assemble("halt").words, assemble("a: set l0=0\nset l1=0\njmp a").words
    c.write(b0, halt * 2 * step)
    for e in range(4):
        c.write(b + e * step, on)
        c.go(1 << e)
        assert c.read(R.glob(R.G_CTRL)) & 15 == 1 << e              # this one runs, and it is its own program
        other = (e + 1) % 4
        assert c.read(b + other * step, 1) != 0 and c.read(b + e * step, 3) != on
        c.go(16 << e)
        assert c.read(b + e * step, 3) == on
        c.write(b + e * step, halt)
    # ports and registers: a program reads every port into its memory; the host reads the registers
    c.write(R.eng(0, R.E_START), [3, 7, 9, 4, 5, 6, 0x33, 0x44, 0x55, 1])
    c.write(R.glob(R.CRC1), [15, 0x1021, 7, 8, 9, 10, 11])
    busy = {ports("G_CTRL"), ports("MBOX") + 3, ports("TIMER"), *(e * 32 + R.E_RXFIFO for e in range(4)), ports("MBOX")}
    seen = c.byte(byteasm("li r2, 256\nldi r3, 0\nli r6, 0x6200\na: st r6, [r0+7]\nnop\n.word 0\nst r1, [r2+0]\naddi r2, r2, 1\naddi r6, r6, 1\naddi r3, r3, 1\nandi r3, 255\nbne a\nhalt")[0], n=40000)
    ports_seen = c.read(256, many)
    assert seen
    for i in range(many):
        assert i in busy or ports_seen[i] == c.read(r0 + i), hex(i)


@says(A, "CSR map: engine e at `e*{0x20}`: CTRL, START, WRAP, DIV_INT, DIV_FRAC, SHIFT, CODE, LANECFG, LANEIN0/{1}, SSCFG, STATUS, TXFIFO, RXFIFO, FLAGS, reflex slots at +{0x10}. "
         "Global at {0x80}: GCTRL (start engines together, byte-engine run/reset), ID, output pin select ({0x82} + pin), CRC0 at {0x90}, CRC1 at {0xA0}, mailbox at {0xB0}, timer at {0xB8}.")
def test_registers(step, one, reflex, top, pins, crc0, crc1, mail, timer):
    c = Chip()
    base = 0x8000
    where = {n: i for i, n in enumerate("CTRL START WRAP DIV_INT DIV_FRAC SHIFT CODE LANECFG LANEIN0 LANEIN1 SSCFG STATUS TXFIFO RXFIFO FLAGS".split())}
    at = lambda e, n: base + e * step + where[n]
    assert one == 1
    for e in range(4):                                              # by what they do
        c.write(R.BANK_BASE + 32 * e, assemble("nop\nnop\nnop\nin l0\npush\nout l1 tsr\nset l2=0").words)
        c.write(at(e, "START"), [3])
        c.write(at(e, "WRAP"), [3 << 8 | 7])
        c.write(at(e, "DIV_INT"), [5])
        c.write(at(e, "DIV_FRAC"), [128])
        c.write(at(e, "SHIFT"), [R.shift_cfg(tx_bits=1, tx_lsb=True)])
        c.write(at(e, "CODE"), [R.code_cfg(tx="nrzi")])
        c.write(at(e, "LANECFG"), [R.lane_cfg({i: {"oe"} for i in range(4)})])
        c.write(at(e, "LANEIN0"), [R.lane_in(R.ui(e), 31)])
        c.write(at(e, "LANEIN1"), [R.lane_in(31, 31)])
        c.write(at(e, "SSCFG"), [1])
        c.write(at(e, "TXFIFO"), [1])
        assert c.read(at(e, "STATUS")) >> 8 & 7 == 1
        c.write(base + e * step + reflex, R.reflex(1, 1, 1, 0))
        c.write(base + pins + 8, [R.pinsel(e, 2)])
        c.ui = 1 << e
        w = c.watched(60, 1 << e)
        assert w[-1] & 1 == 0
        c.write(at(e, "CTRL"), [0])
        assert c.read(base + top) & 15 == 0
        assert c.read(at(e, "RXFIFO")) == 1 and c.read(at(e, "FLAGS")) & 1
    assert c.read(base + top + 1) == 0xC401
    for pin in range(14):
        c.write(base + pins + pin, [0])
    c.put(0x0F, 15)
    for pin in range(14):
        c.write(base + pins + pin, [R.pinsel(0, 0)])
        assert (c.sim.uio_oe & c.sim.uio_out | (c.sim.uo_out & 63) << 8) == 1 << pin
        c.write(base + pins + pin, [0])
    for unit in (crc0, crc1):
        c.write(base + unit, [7, 7, 0, 0, 0, 0, 0])
        c.write(base + unit + 7, [1])
        assert c.read(base + unit + 5) == crc([0] * 7 + [1], 8, 7, 0, 0)
    c.write(base + mail, [1])
    assert c.read(base + mail + 1) & 7 == 1
    c.write(base + timer, [0])
    a = c.read(base + timer)
    b = c.read(base + timer)
    assert 0 < a < b
    c.write(base + top, [15])
    assert c.read(base + top) & 15


@says(I, "Load bit-engine programs at {0x4000}, byte-engine code at {0x0000}, configure the engines at {0x8000} and start them by writing GCTRL ({0x8080}).")
def test_how_to_start(bank, code, engines, start):
    c = Chip()
    c.write(bank, assemble("wait high l1\nset l0=0\nhalt").words)
    c.write(0, byteasm("halt")[0])
    c.write(code, byteasm("ldi r1, 0x59\nout r1, 0x07\nhalt")[0])
    c.write(engines + 7, [R.lane_cfg({0: {"oe"}})])
    c.write(engines + 8, [R.lane_in(R.ui(0), R.ui(1))])
    c.put(0x0F, 15)
    c.write(start, [1])
    assert c.sim.uo_out & 1
    c.ui = 2
    c.clock(10)
    assert not c.sim.uo_out & 1
    c.write(start, [0x100])
    c.clock(50)
    assert c.reg(7) == 0x59


# ---------------------------------------------------------------- 8


@says(A, "First Yosys + ABC mapping to the sg13cmos5l typical library (Dec {18}): about {441}K um2 including the {45}K um2 SRAM, so about {44}% of the ~{1.0} mm2 die",
      "with four {32}x{16} latch stores ({2048} latches in place of the {64}x{16} flop bank)",
      "| Bit-program bank {64}x{16} + {4} read ports | {1024} | {4.5}K | | {4} bit-engines | {4} x {300} | {6}K | | FIFOs, mailbox | {576} | {1.8}K | | {2} CRC units | {200} | {0.8}K | "
      "| Byte-engine core | {180} | {2.5}K | | Host port, CSR bus, crossbar | {200} | {1.5}K | | **Total** | **~{3.4}K** | **~{17}K of ~{32}K** |",
      "The SRAM macro is {236.8} x {191.3} um (about {4.5} % of the area).")
def test_sizes_add_up(day, all_, sram, share, die, n, w, latches, m, w2, m2, w3, ports_, bank, a, engines, e2, each, b, fifos, f, units, crcs, g, core, h, port, i, flops, cells, room, x, y, part):
    near = lambda p, q, t: abs(p - q) <= t
    assert day == 18 and near(all_ / 10 / die, share, 0.5) and near(x * y / 1000, sram, 0.5) and near(x * y / 1e4 / die, part, 0.05)
    assert 4 * n * w == latches and m * w2 == m2 * w3 == bank and ports_ == engines == e2 == 4 and units == 2
    assert near((bank + engines * each + fifos + crcs + core + port) / 1000, flops, 0.05) and near(a + b + f + g + h + i, cells, 0.5) and room == 32
    # queues and mailbox: 2 of 4 x 16 bits for each engine, and two more
    assert near(fifos, (4 * 2 + 2) * 64, 70)


leave(A, "## 5. Mid-plane", "a title")
leave(A, "## 6. Byte-engine", "a title")
leave(A, "| op[15:12] | name | fields | |---|---|---|", "the head of a table; its tests put the number there")
leave(A, "## 7. Host port and memory map", "a title")
leave(A, "| Address | Contents | |---|---|", "the head of a table")
leave(A, "Exact bit fields live in `sw/braavos/regs.py` and the toolchain. ## 8. Area estimate", "a pointer and a title")
leave(A, "(CRC units 15K um2 each after making the byte feed bit-serial). Bit-engines 40K um2 each, bit-program bank and top glue ~110K um2, byte-engine 27K um2. Still to check in place and "
         "route: clock tree, buffering, routing congestion.", "an estimate of Dec 18 for a chip that has changed since")
leave(A, "Dec 22, after place and route at 60 MHz", "a result of that day; the present one is in the build")
leave(A, ": 53% utilization including the SRAM. Original estimate, with the 64x16 shared bank: | Block | Flops | Cells (rough) | |---|---|---|", "the same")
leave(I, "Example programs are in `test/test.py`.", "test_pointers looks for the files")
leave(A, "## 9. Verification `test/` runs the protocols in cocotb on Icarus, against the RTL and against the gate-level netlist with the IHP SRAM model. `verify/README.md` lists the "
         "independent checks: a Python model of the whole chip, proved equal to the Verilog for every state and input (`verify/prove`), properties proved on top of it (an open-drain lane never "
         "drives 1, queues neither lose nor reorder, stuffing keeps the data), random programs beside the model, protocol cores of other people, and sigrok as a judge.", "test_pointers looks "
         "for the files, the proofs run by themselves")
leave(A, "`verify/manual` tests the statements of this document one by one, with the numbers taken from its text.", "this")
