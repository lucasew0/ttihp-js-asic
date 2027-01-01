"""Checks for a chip that has come back from the factory, through nothing but its SPI port.

Two engines and the byte-engine run something random. The other two engines look at four pins each, one pin per clock, and pass
what they see to a CRC unit, which makes one number of it. The byte-engine stops everything on a clock that it counts itself,
so the number doesn't depend on when the host asks: it has to be the number that the simulation gives, or some pin was
wrong on some clock. No logic analyser, and nothing in the chip was made for this."""

import random

from braavos import regs as R
from braavos.byteasm import assemble

JMP, WAIT, OUT, IN, SET, LD, CTL, NOP = range(8)
POLY = 0x04C11DB7
ENGINE_REGS = {R.E_START: 63, R.E_WRAP: 0x3F3F, R.E_DIV_INT: 0xFFFF, R.E_DIV_FRAC: 0xFF, R.E_SHIFT: 0xFFF, R.E_CODE: 0x3FFF, R.E_LANECFG: 0xFFFF,
               R.E_LANEIN0: 0x1F1F, R.E_LANEIN1: 0x1F1F, R.E_SSCFG: 15, **{R.E_REFLEX + i: 0xFF if i & 1 else 0xFFFF for i in range(8)}}


def instruction(r, n=12):
    op = r.choice([JMP, WAIT, OUT, OUT, IN, IN, SET, LD, CTL, CTL])
    if op == JMP:
        return r.randrange(11) << 8 | r.randrange(2) << 12 | r.randrange(4) << 6 | r.randrange(n)
    timing = r.randrange(4) << 11 | r.choice([0, 0, 0, 1, 2, 7]) << 8
    if op == WAIT:
        return op << 13 | timing | r.randrange(16) << 4 | r.choice([0, 0, 1, 1, 1, 2, 3, 4])
    if op == OUT:
        return op << 13 | timing | r.randrange(4) << 6 | r.choice([0, 0, 0, 1, 2, 3]) << 4 | r.randrange(2) << 3
    if op == LD:
        return op << 13 | r.randrange(2) << 12 | r.randrange(3) << 10 | r.randrange(16)
    if op == CTL:
        return op << 13 | timing | r.choice([0, 0, 1, 1, 2, 3, 5, 7]) << 4 | r.randrange(16)
    return op << 13 | timing | r.randrange(256)


def engine(r, n=12):
    """(n random instructions, registers)"""
    regs = {R.E_START: r.randrange(n), R.E_WRAP: r.randrange(n // 2) << 8 | r.randrange(n // 2, n), R.E_DIV_INT: r.choice([1, 1, 2, 3, 5]),
            R.E_DIV_FRAC: r.choice([0, r.randrange(256)]), R.E_SHIFT: r.choice([0xC00, r.randrange(4096)]) | r.randrange(256), R.E_CODE: r.randrange(1 << 14),
            R.E_LANECFG: r.choice([0x8888, 0x8888, 0x1111, r.randrange(1 << 16)]), R.E_SSCFG: r.randrange(16)}
    for slot in range(4):
        regs[R.E_REFLEX + 2 * slot] = r.choice([0, 0x0100, 0x0101, 0x0302, r.randrange(1 << 16)])
        regs[R.E_REFLEX + 2 * slot + 1] = r.choice([0, 0x80]) | r.randrange(128)
    return [instruction(r, n) for _ in range(n)] + [0], regs


def byte_program(r, engines, clocks, branches=1):
    """Random work on registers, memory and the two engines; then all numbers to memory, and the stop."""
    out = [0x2000 | 7 << 9, 0x3001 | 7 << 9]                                            # r7 = 256
    out += [0x2000 | i << 9 | r.randrange(256) for i in range(1, 7)] + [0x3000 | i << 9 | r.randrange(256) for i in range(1, 7)]
    n = r.randrange(20, 50)
    for k in range(n):
        d, s = r.randrange(7) << 9, r.randrange(7) << 6
        port = r.choice(engines) * 32
        op = r.choice([0, 0, 0, 0, 1, 1, 4, 5, 6, 7, 7, *[8] * branches, 12, 13, 14, 14])
        out.append({0: d | s | r.randrange(8), 1: 0x1000 | d | s | r.randrange(64), 4: 0x4000 | d | 7 << 6 | r.randrange(32), 5: 0x5000 | d | 7 << 6 | r.randrange(32),
                    6: 0x6000 | d | port + r.choice([R.E_STATUS, R.E_RXFIFO, R.E_RXFIFO, R.E_FLAGS, R.E_PC, R.E_YCNT]),
                    7: 0x7000 | d | port + r.choice([R.E_TXFIFO, R.E_TXFIFO, R.E_FLAGS]), 8: 0x8000 | r.randrange(7) << 8 | r.randrange(4) % (n - k),
                    12: 0xC000 | d | r.randrange(256), 13: 0xD000 | d | r.randrange(256), 14: 0xE000 | d | r.randrange(32)}[op])
    out += [0x5000 | i << 9 | 7 << 6 | i for i in range(7)]
    out += [0x2000 | 1 << 9 | clocks // 10, 0x1000 | 1 << 9 | 1 << 6 | 63, 0x8000 | 2 << 8 | 0xFE]         # wait
    return out + [0x2000 | 1 << 9 | 0xF0, 0x7000 | 1 << 9 | R.G_CTRL, 0xF001]


class Tester:
    """The host. `log(kind, words)` takes what it reads: "read" for ordinary registers and memory, "sign" for the numbers of the pins."""

    def __init__(self, board, log):
        self.b, self.log, self.turn = board, log, 0

    def read(self, addr, n=1, kind="read"):
        self.b.kind, self.b.half = kind, 4
        words = self.b.read(addr, n)
        self.b.kind, self.b.half = None, 2
        self.log(kind, words)
        return words

    def write(self, addr, *words):
        self.b.write(addr, *words)

    def queue(self, e):
        """The words that wait in a receive queue: an empty one shows whatever was in it before."""
        for _ in range(self.read(R.eng(e, R.E_STATUS), 2)[0] >> 11 & 7):
            self.read(R.eng(e, R.E_RXFIFO))

    def wash(self):
        """Known words in every queue, which a reset only empties: a program may read an empty one."""
        for e in range(4):
            self.write(R.BANK_BASE + 32 * e, *[CTL << 13 | 1 << 4] * 4, CTL << 13 | 6 << 4)
            for _ in range(4):
                self.write(R.eng(e, R.E_TXFIFO), 0)
        for _ in range(4):
            self.write(R.glob(R.MBOX), 0)
        program, _ = assemble(f"out r0, {R.MBOX}\n" * 4 + "halt")
        self.write(0, *program)
        self.write(256, *[0] * 40)
        self.write(R.glob(R.G_CTRL), 0x10F)
        self.b.clock(100)
        self.b.clock(8, rst_n=0)
        self.b.clock(8)

    def registers(self, r):
        """Every register and memory word that keeps what is written"""
        seed = r.random()
        for flip in (0, 0xFFFF):
            r2 = random.Random(seed)
            for e in range(4):
                for a, mask in ENGINE_REGS.items():
                    self.write(R.eng(e, a), (r2.randrange(1 << 16) ^ flip) & mask)
            self.write(R.glob(R.G_PINSEL), *[(r2.randrange(32) ^ flip) & 31 for _ in range(14)])
            for c in (R.CRC0, R.CRC1):
                self.write(R.glob(c), *[(r2.randrange(1 << 16) ^ flip) & (0x7FF if i == 0 else 0xFFFF) for i in range(7)])
            self.write(R.BANK_BASE, *[r2.randrange(1 << 16) ^ flip for _ in range(128)])
            for e in range(4):
                for a in ENGINE_REGS:
                    self.read(R.eng(e, a))
            self.read(R.glob(R.G_CTRL), 16)
            self.read(R.glob(R.CRC0), 7)
            self.read(R.glob(R.CRC1), 7)
            self.read(R.BANK_BASE, 128)
        self.write(0, *[r2.randrange(1 << 16) for _ in range(512)])
        self.read(0, 512)
        self.write(R.glob(R.MBOX), 0x1234, 0xFEDC)
        self.read(R.glob(R.MBOX_STAT))

    def inputs(self, r):
        """Every pin into every engine, as the board sets it"""
        self.write(R.glob(R.G_PINSEL), *[0] * 14)
        for e in range(4):
            self.write(R.BANK_BASE + 32 * e, *[IN << 13 | lane << 6 for lane in range(4)], CTL << 13 | 1 << 4, CTL << 13 | 6 << 4)
            self.write(R.eng(e, R.E_WRAP), 63)
        for turn in range(12):
            if turn % 2 == 0:
                uio, ui = r.randrange(256), r.randrange(32)
            self.b.uio, self.b.ui = (uio, ui) if turn % 2 else (uio ^ 255, ui ^ 31)
            for e in range(4):
                s = [([*range(8), *range(16, 21), 8 + e][(lane + 4 * e + turn // 2 * 3) % 14]) for lane in range(4)]
                self.write(R.eng(e, R.E_LANEIN0), s[0] | s[1] << 8, s[2] | s[3] << 8)
            self.write(R.glob(R.G_CTRL), 15)
            self.b.clock(20)
            for e in range(4):
                self.queue(e)

    def random(self, r, n=12):
        """One random run"""
        self.wash()
        place = r.sample(range(4), 4)
        busy, signers = place[:2], place[2:]
        pins = r.sample(range(14), 8)
        self.b.uio, self.b.ui = r.randrange(256), r.randrange(32)                          # the board holds the inputs still
        select = [0] * 14
        for k, pin in enumerate(pins):
            select[pin] = R.pinsel(busy[k % 2], k // 2)
        self.write(R.glob(R.G_PINSEL), *select)
        for e in busy:
            program, regs = engine(r, n)
            self.write(R.BANK_BASE + 32 * e, *program)
            for a, v in regs.items():
                self.write(R.eng(e, a), v)
            s = [r.choice([r.choice(pins), r.randrange(21)]) for _ in range(4)]
            self.write(R.eng(e, R.E_LANEIN0), s[0] | s[1] << 8, s[2] | s[3] << 8)
            for _ in range(r.randrange(3)):
                self.write(R.eng(e, R.E_TXFIFO), r.randrange(1 << 16))
        for k, (e, crc) in enumerate(zip(signers, r.sample((R.CRC0, R.CRC1), 2))):
            look = pins[4 * k:4 * k + 4]                   # as inputs they have the same numbers
            self.write(R.BANK_BASE + 32 * e, *[IN << 13 | lane << 6 | 0x10 for lane in range(4)])
            for a, v in ((R.E_START, 0), (R.E_WRAP, 3), (R.E_DIV_INT, 1), (R.E_DIV_FRAC, 0), (R.E_SHIFT, 0), (R.E_CODE, 0), (R.E_LANECFG, 0)):
                self.write(R.eng(e, a), v)
            self.write(R.eng(e, R.E_LANEIN0), look[0] | look[1] << 8, look[2] | look[3] << 8)
            self.write(R.glob(crc), 31 | 1 << 6 | e << 7 | 1 << 9, POLY & 0xFFFF, POLY >> 16, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF)
        self.write(0, *byte_program(r, busy, r.randrange(300, 900), 1 if n == 12 else 6))
        self.write(R.glob(R.G_CTRL), 0x400)
        self.write(R.glob(R.G_CTRL), 0x10F)
        self.b.clock(1600)
        for e in busy:
            self.read(R.eng(e, R.E_FLAGS), 2)
            self.read(R.eng(e, R.E_YCNT), 2)
            self.queue(e)
        self.read(256, 32)
        self.read(R.glob(R.G_CTRL))
        for crc in (R.CRC0, R.CRC1):
            self.read(R.glob(crc + 5), 2, "sign")

    def wide(self, r):
        """The same with programs that jump all over an engine's store and more branches: for gates that are only late."""
        self.random(r, 31)

    def busy(self, r):
        """What random programs seldom reach: full queues, the mailbox, the timer, the CRC units as calculators, calls, slow ticks.

        Two engines send, two receive and the byte-engine keeps all eight queues moving. A receiver never waits, so nothing hangs."""
        self.wash()
        a, b, c, d = place = r.sample(range(4), 4)
        pins = r.sample(range(14), 2)
        self.b.uio, self.b.ui = r.randrange(256), r.randrange(32)
        select = [0] * 14
        for tx, rx, pin in ((a, b, pins[0]), (c, d, pins[1])):
            select[pin] = R.pinsel(tx, 0)
            ticks, clocks = r.randrange(8), r.choice([1, 2, 3])
            regs = {R.E_START: 0, R.E_DIV_INT: clocks, R.E_DIV_FRAC: r.randrange(256), R.E_SHIFT: r.randrange(256) | r.randrange(4) << 8 | 0xC00,
                    R.E_CODE: r.randrange(3) * 5 | r.randrange(1, 8) << 4 | r.randrange(2) << 7 | r.randrange(2) * 0x300 | r.randrange(8) << 10,
                    R.E_LANECFG: r.choice([8, 10]), R.E_LANEIN0: pin, R.E_LANEIN1: 0, R.E_SSCFG: r.randrange(16)}
            self.write(R.BANK_BASE + 32 * tx, OUT << 13 | r.randrange(4) << 11 | ticks << 8 | 8, NOP << 13 | r.randrange(8) << 8, JMP << 13 | 6 << 8)
            self.write(R.BANK_BASE + 32 * rx, IN << 13 | ticks << 8 | 0x30, NOP << 13 | r.randrange(8) << 8, JMP << 13 | 8 << 8)
            for e in (tx, rx):
                for reg, v in {**regs, R.E_WRAP: r.randrange(3)}.items():
                    self.write(R.eng(e, reg), v)
        self.write(R.glob(R.G_PINSEL), *select)
        for crc in (R.CRC0, R.CRC1):
            self.write(R.glob(crc), r.randrange(32) | r.randrange(2) << 5 | r.randrange(2) << 10, *[r.randrange(1 << 16) for _ in range(6)])
        self.write(R.glob(R.TIMER), 0)                          # no early timer event
        words = [r.randrange(1 << 16) for _ in range(8)]
        for w in words[:4]:
            self.write(R.glob(R.MBOX), w)
        q = lambda e, reg: 32 * e + reg
        text = ["li r7, 400"] + [f"li r{i}, {r.randrange(1 << 16)}" for i in range(1, 6)]
        n = 0

        def keep(reg):
            nonlocal n
            text.append(f"st {reg}, [r7+{n - 32}]" if n >= 32 else f"st {reg}, [r7{n - 32:+}]")
            n += 1
        for i in range(4):
            text += [f"in r{i + 1}, {R.MBOX}", f"in r6, {R.MBOX_STAT}"]
            keep("r6")
            text.append(f"out r{r.randrange(1, 5)}, {R.MBOX}")
        for value in (r.choice([0x0FF0, 0x7FF0, 0x00F0]), 0xFFC0):
            text += [f"li r6, {value}", f"out r6, {R.TIMER}"] + ["nop"] * r.randrange(4) + [f"in r6, {R.TIMER}"]
            keep("r6")
        text += ["waitev 0x80", f"in r6, {R.TIMER}"]
        keep("r6")
        for crc in r.sample((R.CRC0, R.CRC1), 2):
            for _ in range(2):
                text += [f"out r{r.randrange(1, 6)}, {crc + 7}"] + ["nop"] * 2
            for reg in (5, 6):
                text.append(f"in r6, {crc + reg}")
                keep("r6")
        for k in range(5):
            text += [f"out r{r.randrange(1, 6)}, {q(e, R.E_TXFIFO)}" for e in (a, c, a, c)[:4 if k < 2 else 2]] + ["call mix"]
            for e in (b, d):
                text += [f"waitev {1 << e}", f"in r6, {q(e, R.E_RXFIFO)}"]
                keep("r6")
            if k == 2:
                text += ["waitev 0x10", f"in r6, {q(a, R.E_STATUS)}"]
                keep("r6")
        text += [f"ldi r1, {r.randrange(2)}", f"out r1, {R.HOST_IRQ}", "ldi r1, 0xF0", f"out r1, {R.G_CTRL}", "halt", "mix: mov r6, r7", "li r7, 0"][:-1]
        mixed = [f"{r.choice(['add', 'sub', 'xor', 'or', 'and'])} r{i}, r{r.randrange(1, 6)}" for i in range(1, 6)]
        text += mixed + [f"addi r{r.randrange(1, 6)}, r{r.randrange(1, 6)}, {r.randrange(-32, 32)}", "xor r1, r3", "sub r2, r5", "jr r6"]
        text = [t.replace("call mix", "jal r6, mix") for t in text if t != "mix: mov r6, r7"]
        at = next(i for i, t in enumerate(text) if t == "halt") + 1
        text[at] = "mix: " + text[at]
        program, _ = assemble("\n".join(text))
        self.write(0, *program)
        self.write(R.glob(R.G_CTRL), 0x400)
        self.write(R.glob(R.G_CTRL), 0x10F)
        self.b.clock(6000)
        for e in place:
            self.read(R.eng(e, R.E_FLAGS), 2)
            self.read(R.eng(e, R.E_YCNT), 2)
            self.queue(e)
        self.read(368, n)
        self.read(R.glob(R.MBOX_STAT), 3)
        for _ in range(4):
            self.read(R.glob(R.MBOX))
        self.read(R.glob(R.CRC0 + 5), 2)
        self.read(R.glob(R.CRC1 + 5), 2)
        self.read(R.glob(R.G_CTRL))

    def listen(self, r):
        """Receive queues filled to the last word, and the reflex slots: one that fits, others that miss by a bit."""
        self.wash()
        a, b, c, d = place = r.sample(range(4), 4)
        pins = r.sample(range(14), 2)
        self.b.uio, self.b.ui = r.randrange(256), r.randrange(32)
        select = [0] * 14
        for tx, rx, pin in ((a, b, pins[0]), (c, d, pins[1])):
            select[pin] = R.pinsel(tx, 0)
            clocks, lsb = r.choice([5, 6, 7]), r.randrange(2)
            words = [r.randrange(1 << 16) for _ in range(4)]
            regs = {R.E_START: 0, R.E_DIV_FRAC: 0, R.E_SHIFT: 0xC00 | lsb * 0x300, R.E_CODE: 0, R.E_LANECFG: 8,
                    R.E_LANEIN0: pin | pin << 8, R.E_LANEIN1: pin | pin << 8, R.E_SSCFG: 0}
            self.write(R.BANK_BASE + 32 * tx, OUT << 13)
            self.write(R.BANK_BASE + 32 * rx, LD << 13 | 1 << 12 | 63, IN << 13 | r.randrange(4) << 6, JMP << 13 | 2 << 8 | 1,
                       OUT << 13 | 1 << 6 | 3 << 4, JMP << 13 | 4 << 8 | 1 << 12 | 6, CTL << 13 | 2 << 4, CTL << 13 | 6 << 4)
            for e, wrap, div in ((tx, 0, 2 * clocks), (rx, 63, clocks)):
                for reg, v in {**regs, R.E_WRAP: wrap, R.E_DIV_INT: div}.items():
                    self.write(R.eng(e, reg), v)
            count = r.randrange(8, 17)
            bits = [words[-1] >> (i if lsb else 15 - i) & 1 for i in range(count)][-8:]
            byte = sum(x << (i if lsb else 7 - i) for i, x in enumerate(bits))
            good = r.randrange(5)                                               # 4: none fits
            for slot in range(4):
                miss = 0 if slot == good else 1 << r.randrange(8)
                mask = r.choice([255, 255, 1 << r.randrange(8), r.randrange(256)]) | miss
                self.write(R.eng(rx, R.E_REFLEX + 2 * slot), mask << 8 | (byte ^ miss) & mask, 0x80 | r.randrange(4) << 5 | count)
            for w in words:
                self.write(R.eng(tx, R.E_TXFIFO), w)
        self.write(R.glob(R.G_PINSEL), *select)
        self.stop_after(150)
        self.finish(place, 1800)

    def slow(self, r):
        """Long ticks: every bit of the dividers and counters."""
        self.wash()
        self.b.uio, self.b.ui = r.randrange(256), r.randrange(32)
        self.write(R.glob(R.G_PINSEL), *[R.pinsel(p % 4, p // 4) for p in range(14)])
        for e in range(4):
            self.write(R.BANK_BASE + 32 * e, LD << 13 | r.randrange(256), LD << 13 | 1 << 12 | r.randrange(256), OUT << 13 | r.randrange(8) << 8,
                       IN << 13 | 0x20, JMP << 13 | 1 << 8 | 2, JMP << 13 | 2 << 8 | 2)
            low, high = [(1 << 15, 1 << 16), (1 << 12, 1 << 14), (1 << 8, 1 << 10), (16, 64)][(e + self.turn) % 4]
            for reg, v in {R.E_START: 0, R.E_WRAP: 5, R.E_DIV_INT: r.randrange(low, high), R.E_DIV_FRAC: r.randrange(256), R.E_SHIFT: 0xC00,
                           R.E_CODE: 0x300 | r.randrange(1, 8) << 4, R.E_LANECFG: 0x8888, R.E_LANEIN0: 8 + e, R.E_LANEIN1: 0, R.E_SSCFG: 0}.items():
                self.write(R.eng(e, reg), v)
            self.write(R.eng(e, R.E_TXFIFO), r.randrange(1 << 16))
        self.turn += 1
        self.stop_after(9000)
        self.finish(range(4), 91000)

    def stop_after(self, loops):
        """The byte-engine stops the engines, and itself, some 10 clocks times `loops` after the start."""
        program, _ = assemble(f"li r1, {loops}\nw: addi r1, r1, -1\nbne w\nldi r1, 0xF0\nout r1, {R.G_CTRL}\nhalt")
        self.write(0, *program)

    def finish(self, place, clocks):
        self.write(R.glob(R.G_CTRL), 0x400)
        self.write(R.glob(R.G_CTRL), 0x10F)
        self.b.clock(clocks)
        for e in place:
            self.read(R.eng(e, R.E_FLAGS), 2)
            self.read(R.eng(e, R.E_YCNT), 2)
            self.queue(e)
        self.read(R.glob(R.G_CTRL))
