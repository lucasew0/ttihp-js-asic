"""Random programs, settings and pin activity: the Verilog and the golden model in step, every clock.

When they part, Hypothesis shrinks the case: fewer instructions, fewer settings, fewer clocks, until
nothing can be left out, and prints it."""

import os

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from braavos import regs as R
from braavos.byteasm import assemble as basm
from design import AHEAD, CHIP, ENGINE, EXTRAS, HAS_TWINS, FIXES, SEARCH, TOP, examples
from lib.sim import Sim
from model.chip import Chip
from model.engine import Engine, Fifos
from model.parts import Crc, Fifo

Engine.extras = EXTRAS
Crc.settings = 0x1FFF if EXTRAS else 0x7FF

# ---------------------------------------------------------------------------------------------
# What to try
# ---------------------------------------------------------------------------------------------
word = st.integers(0, 0xFFFF)
FLOPS = [f for f in CHIP if not f.endswith("braavos_store.v")] + [os.path.join(os.path.dirname(os.path.abspath(__file__)), "store_flops.v")]
FEEDS = st.builds(lambda how, more: how | more << 10, st.integers(0, 0x7F), st.just(0) | st.integers(0, 15))        # with lookups and HOLD
GUARD = st.builds(lambda pin, bits, lanes: pin | bits << 5 | lanes << 12, st.sampled_from([0, 1, 2, 3, 8, 9, 16, 17]) | st.integers(0, 31),
                  st.integers(0, 15) | st.just(2), st.integers(0, 15))
CRC_CFG = st.builds(lambda a, b: a & 0x7FF | b << 12, word, st.integers(0, 1))      # everything but the search
CHECKSUM = st.sampled_from([0, 0, 0, 1])              # OUT and IN with a bit of the checksum


@st.composite
def bit_instruction(draw):
    """Any instruction, with the useful ones more often than chance gives them."""
    op = draw(st.sampled_from([0, 1, 2, 2, 3, 3, 4, 5, 6, 6, 7]))
    if op == 0:
        return draw(st.integers(0, 10)) << 8 | draw(st.integers(0, 1)) << 12 | draw(st.integers(0, 3)) << 6 | draw(st.integers(0, 12))
    timing = draw(st.integers(0, 3)) << 11 | draw(st.sampled_from([0, 0, 0, 1, 2, 7])) << 8
    if op == 1:
        return 1 << 13 | timing | draw(st.integers(0, 15)) << 4 | draw(st.sampled_from([0, 0, 1, 1, 1, 2, 3, 4]))
    if op == 2:
        return 2 << 13 | timing | draw(st.integers(0, 3)) << 6 | draw(st.sampled_from([0, 0, 0, 1, 2, 3])) << 4 | draw(st.integers(0, 1)) << 3 | draw(CHECKSUM)
    if op == 6:
        return 6 << 13 | timing | draw(st.sampled_from([0, 0, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9])) << 4 | draw(st.integers(0, 15))
    if op == 5:
        return 5 << 13 | draw(st.integers(0, 1)) << 12 | draw(st.integers(0, 2)) << 10 | draw(st.integers(0, 15))
    return op << 13 | timing | draw(st.integers(0, 255))


@st.composite
def engine_settings(draw):
    """The registers of one engine as {offset: value}; what is left out keeps its reset value."""
    top = draw(st.integers(0, 11))
    s = {R.E_WRAP: draw(st.integers(0, top)) << 8 | top, R.E_DIV_INT: draw(st.sampled_from([0, 1, 2, 3, 5, 8]))}
    rare = {R.E_DIV_FRAC: st.integers(0, 255), R.E_SHIFT: st.integers(0, 0xFFF), R.E_CODE: word, R.E_LANECFG: word,
            R.E_SSCFG: st.integers(0, 15), R.E_START: st.integers(0, 11)}
    for reg, values in rare.items():
        if draw(st.booleans()):
            s[reg] = draw(values)
    for slot in range(draw(st.integers(0, 4))):
        s[R.E_REFLEX + 2 * slot] = draw(st.sampled_from([0, 0x0100, 0x0101, 0x0302])) if draw(st.booleans()) else draw(word)
        s[R.E_REFLEX + 2 * slot + 1] = 0x80 | draw(st.integers(0, 0x7F) if draw(st.booleans()) else st.sampled_from([1, 2, 8, 0x21, 0x68]))
    return s


# ---------------------------------------------------------------------------------------------
# One engine, straight on its ports
# ---------------------------------------------------------------------------------------------
@st.composite
def engine_actions(draw):
    """[(clocks, wires, register write or None, register being read, pop)]"""
    any_register = st.integers(0, 31)
    write = st.tuples(st.sampled_from([12, 12, 12, 12, 14, 14, 15, 0, 6]) | any_register, word).map(
        lambda w: (w[0], w[1] & 0xFF) if w[0] == R.E_DIV_FRAC else w)     # the model has no pins on half clocks (half/ checks them)
    return draw(st.lists(st.tuples(st.integers(1, 12), st.integers(0, 15), st.none() | write,
                                   st.sampled_from([11, 13, 14, 15, 24, 25, 6]) | any_register, st.booleans(), st.integers(0, 3)), min_size=1, max_size=40))


@given(st.lists(bit_instruction(), min_size=1, max_size=12), engine_settings(), engine_actions(), st.integers(0, 15))
@settings(max_examples=examples(1500))
def test_bit_engine(program, config, actions, loop):
    """`loop`: lanes that read back their own output, like a pin does."""
    s, m, tx, rx = Sim(ENGINE, "braavos_bit_engine"), Engine(FIXES), Fifo(), Fifo()
    for n in ("csr_we", "csr_re", "csr_addr", "csr_wdata", "g_start", "g_stop", "instr", "lane_in") + (("tx_sum", "rx_sum") if EXTRAS else ("lrn_pop", "lrn_push", "lrn_flush", "lrn_wdata")):
        setattr(s, n, 0)
    s.rst = 1
    s.clock()
    s.rst = 0

    def clock(wires, write=None, start=0, reading=11, pop=False, sums=0):
        out, oe = m.lane_out()
        level = (out & oe) | (oe ^ 15)
        wires = (wires & ~loop & 15) | (level & loop)
        instr = program[m.s.pc] if m.s.pc < len(program) else 0xE000
        s.instr, s.lane_in, s.g_start = instr, wires, start
        if EXTRAS:
            s.tx_sum, s.rx_sum = sums & 1, sums >> 1
        s.csr_we, s.csr_re = int(write is not None), int(pop and write is None)
        s.csr_addr, s.csr_wdata = write or (reading, 0)
        s.settle()
        assert (s.pc_o, s.running) == (m.s.pc, m.s.run)
        assert (s.lane_out, s.lane_oe) == (out, oe), "pins"
        assert (s.rx_avail, s.tx_space, s.irq) == (int(rx.level > 0), int(tx.level < 4), m.s.irq)
        if write is None:
            assert s.csr_rdata == m.read(reading, tx.level, rx.level, rx.head), f"register {reading}"
        act = m.step(instr, wires, Fifos(tx.head, int(tx.level == 0), int(rx.level == 4), sums & 1, sums >> 1), int(write is not None),
                     *(write or (0, 0)), g_start=start)
        for name in ("tx_crc", "rx_crc"):
            v, b = getattr(act, name)
            assert getattr(s, name + "_v") == v and (not v or getattr(s, name + "_bit") == b), name
        assert (s.crc_init_tx, s.crc_init_rx) == (act.crc_init_tx, act.crc_init_rx)
        if EXTRAS:
            assert (s.tx_sum_v, s.rx_sum_v) == (act.tx_sum, act.rx_sum), "checksum bit used"
            assert (s.tx_keep | s.rx_keep << 1, s.tx_undo | s.rx_undo << 1) == (act.keep, act.undo), "keep, undo"
        tx.step(write is not None and write[0] == 12, write and write[1], act.tx_pop, act.undo & 1)
        rx.step(act.rx_push, act.rx_data, pop and write is None and reading == 13, act.undo >> 1)
        s.clock()

    for reg, v in config.items():
        clock(15, (reg, v))
    clock(15, start=1)
    for clocks, wires, write, reading, pop, sums in actions:
        clock(wires, write, reading=reading, pop=pop, sums=sums)
        for _ in range(clocks - 1):
            clock(wires, reading=reading, sums=sums)


# ---------------------------------------------------------------------------------------------
# The whole chip, from its pins
# ---------------------------------------------------------------------------------------------
class Pair:
    """Chip and model on the same board: pulled-up bidirectional pins that the test can pull low."""

    def __init__(self, half=3, chip=CHIP):
        self.chip, self.model, self.half = Sim(chip, TOP), Chip(FIXES, SEARCH, AHEAD), half
        self.chip.ena, self.spi, self.ui, self.low, self.n = 1, 1 << 6, 0, 0, 0
        for _ in range(4):
            self.clock(0)
        for _ in range(4):
            self.clock()

    def clock(self, rst_n=1, n=1):
        c, m = self.chip, self.model
        for _ in range(n):
            if self.n >= 4:         # outputs are defined once the reset has come through
                got, want = (c.uo_out, c.uio_out, c.uio_oe), m.outputs()
                assert got == want, f"clock {self.n}: chip (uo, uio, oe) = {got}, model {want}"
            _, out, oe = m.outputs()
            uio = ((out & oe) | (oe ^ 255)) & (self.low ^ 255)
            c.ui_in, c.uio_in, c.rst_n = self.spi | self.ui, uio, rst_n
            c.clock()
            m.step(self.spi | self.ui, uio, rst_n)
            self.n += 1

    def transfer(self, data):
        self.spi, out = 0, []
        self.clock(n=self.half)
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                self.spi = ((byte >> i) & 1) << 5
                self.clock(n=self.half)
                v = v << 1 | self.chip.uo_out >> 7
                self.spi |= 1 << 7
                self.clock(n=self.half)
                self.spi &= ~(1 << 7)
            out.append(v)
        self.clock(n=self.half)
        self.spi = 1 << 6
        self.clock(n=self.half)
        return out

    def write(self, addr, words):
        self.transfer([2, addr >> 8, addr & 255] + [b for w in words for b in (w >> 8, w & 255)])

    def read(self, addr, n):
        d = self.transfer([3, addr >> 8, addr & 255, 0] + [0] * (2 * n))[4:]
        return [d[2 * i] << 8 | d[2 * i + 1] for i in range(n)]


# Registers r1 to r6 and the three flags go to memory, where the host can see them
SHOW, _ = basm("""
        ldi  r7, 128
""" + "".join(f"        st r{i}, [r7+{i}]\n" for i in range(1, 7)) + "".join(f"""
        ldi  r6, 0
        {branch} 1
        ldi  r6, 1
        st   r6, [r7+{at}]
""" for branch, at in (("bcc", 7), ("bne", 8), ("bpl", 9))))
for _k, _w in enumerate(SHOW):                                          # branch over one word, wherever it stands
    if _w >> 12 == 8:
        SHOW[_k] = _w & 0xFF00 | 1


@st.composite
def byte_program(draw):
    """Straight-line work on registers, memory and the chip's registers, ending in a jump to its start."""
    out = [0x2000 | r << 9 | draw(st.integers(0, 255)) for r in range(1, 7)]    # LDI: numbers to work on
    for _ in range(draw(st.integers(0, 14))):
        op = draw(st.sampled_from([0, 0, 1, 2, 2, 3, 4, 5, 6, 6, 7, 7, 8, 11, 12, 13, 14]))
        w = draw(st.integers(0, 0xFFF))
        if op in (4, 5):
            w = w & 0xE00 | draw(st.integers(0, 63))                        # [r0 + imm]
        elif op in (6, 7):
            port = draw(st.sampled_from([0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x2C, 0x2D, 0x90, 0x95, 0x97, 0xA7, 0xB0, 0xB1, 0xB2, 0xB8] + (list(range(0xC0, 0xD0)) if EXTRAS else [])))
            w = w & 0xE00 | port
        elif op == 8:
            w = draw(st.integers(0, 6)) << 8 | draw(st.integers(0, 2))      # short, forwards
        elif op == 11:
            w = draw(st.sampled_from([0x10, 0x11, 0x20, 0x80, 0xFF]))
        out.append(op << 12 | w)
    return out + SHOW + [0x9000]


@st.composite
def board(draw):
    engines = draw(st.lists(st.tuples(st.lists(bit_instruction(), min_size=1, max_size=12), engine_settings(),
                                      st.lists(st.integers(0, 20), min_size=4, max_size=4)), min_size=1, max_size=2))
    return dict(engines=engines, first=draw(st.integers(0, 3)), pins=draw(st.dictionaries(st.integers(0, 13), st.integers(0, 31), max_size=6)),
                byte=draw(st.none() | byte_program()), registers=draw(st.lists(st.integers(0, 0xCF), min_size=6, max_size=6)),
                feeder=draw(st.dictionaries(st.integers(0, 3), st.tuples(st.sampled_from([0x80, 0x88]) | st.just(0), FEEDS,
                                                                         st.integers(0, 511) | st.integers(0, 30), st.integers(0, 40)), max_size=4)),
                crc=draw(st.none() | st.tuples(CRC_CFG, word, word, word, word)),
                guards=draw(st.dictionaries(st.integers(0, 3), GUARD, max_size=2)),
                twin=draw(st.none() | st.tuples(st.sampled_from([1, 1, 3, 0x11, 0x31, 0x33]), st.booleans())),
                search=draw(st.none() | st.tuples(CRC_CFG | st.integers(0x800, 0x1FFF), word, word, word, word, word, word, st.integers(0, 0x3FFF))),
                after=draw(st.lists(st.tuples(st.integers(1, 60), st.integers(0, 31), st.integers(0, 255), st.none() | word), max_size=12)))


@given(board())
@settings(max_examples=examples(150))
def test_chip(b):
    """One or two engines, the byte-engine, the CRC unit and the host at once."""
    p = Pair(half=2)
    twin, order = b["twin"] if HAS_TWINS else None, [(b["first"] + k) % 4 for k in range(len(b["engines"]))]
    if twin:
        if twin[1]:                                                     # what is left in the copy's store makes the two part
            p.write(R.BANK_BASE + 32 * (order[0] | 1) + 2, [0x8010])
            order = [e & 2 for e in order]
        p.write(R.glob(R.TWIN), [twin[0]])
    for e, (program, config, sources) in zip(order, b["engines"]):
        if twin and twin[1]:
            program = program[:2]
        p.write(R.BANK_BASE + 32 * e, program)
        for reg, v in config.items():
            p.write(R.eng(e, reg), [v])
        p.write(R.eng(e, R.E_LANEIN0), [sources[0] | sources[1] << 8, sources[2] | sources[3] << 8])
    for pin, sel in b["pins"].items():
        p.write(R.glob(R.G_PINSEL + pin), [sel])
    if b["crc"]:
        c = b["crc"]
        p.write(R.glob(R.CRC0), [c[0], c[1], c[2], c[3], c[4]])
    if b["search"] and SEARCH:
        p.write(R.glob(R.CRC1), b["search"])
    if b["byte"]:
        p.write(R.SRAM_BASE, b["byte"])
    for k, v in b["guards"].items():
        p.write(R.glob(R.GUARD + k), [v])
    for ch, (run, how, at, n) in b["feeder"].items() if EXTRAS else ():
        p.write(R.glob(0xC1 + 4 * ch), [at, n])
        p.write(R.glob(0xC0 + 4 * ch), [run | how])
    p.write(R.glob(R.G_CTRL), [(0x100 if b["byte"] else 0) | sum(1 << e for e in set(order))])
    e = order[0]
    for clocks, ui, low, send in b["after"]:
        p.ui, p.low = ui, low
        p.clock(n=clocks)
        if send is not None:
            p.write(R.eng(e, R.E_TXFIFO), [send])
    if b["byte"]:
        p.clock(n=150)                                                  # enough for the whole program
    # What the pins do not show. Reads need SCK at clk / 8, writes do not.
    p.half = 4
    p.read(R.eng(e, R.E_STATUS), 1)
    p.read(R.eng(e, R.E_RXFIFO), 1)
    p.read(R.glob(R.CRC0 + 5), 2)
    p.read(R.glob(R.CRC1 + 5), 3)
    p.read(R.glob(R.MBOX), 1)
    if twin:
        differ = p.read(R.glob(R.TWIN), 1)[0] >> 8 & 3
        event("twins differ" if differ else "twins agree")
        assert differ == 0 or twin[1], "nothing was wrong"
    for a in b["registers"]:
        p.read(R.CSR_BASE + a, 1)
    if b["byte"]:
        p.write(R.glob(R.G_CTRL), [0x200])
        p.read(R.glob(R.BE_STAT), 1)
        assert p.read(R.SRAM_BASE + 128, 10) == p.model.ram[128:138]


@given(st.lists(st.tuples(st.integers(0, 0x1FF) | st.integers(0x4000, 0x407F), st.lists(word, min_size=1, max_size=5)),
                min_size=1, max_size=6), st.integers(4, 6))
@settings(max_examples=examples(60))
def test_memories(writes, half):
    """Program stores and SRAM hold what the host wrote, also in bursts and up to SCK = clk / 8."""
    p, memory = Pair(half), {}
    size = lambda a: 0x200 if a < 0x4000 else 0x4080
    for addr, words in writes:
        words = words[:size(addr) - addr]
        p.write(addr, words)
        memory.update((addr + i, w) for i, w in enumerate(words))
    for addr, words in writes:
        words = words[:size(addr) - addr]
        assert p.read(addr, len(words)) == [memory[addr + i] for i in range(len(words))]


SETTINGS = {0x47: 0xFFFF, 0x67: 0xFFFF, 0x82: 31, 0x8F: 31, 0x91: 0xFFFF, 0x92: 0xFFFF, 0xA1: 0xFFFF}     # ports that keep what is written
DATA = 0x140                    # r7 of the programs below: data at DATA - 32 to DATA + 31


@st.composite
def calculation(draw):
    """A program that gives the same result whatever its timing: every calculation, loads and stores, jumps forwards,
    instructions that it changes itself, settings written and read back; the middle part runs several times. It ends by storing registers and flags."""
    reg, any_register = st.integers(1, 6), st.integers(0, 7)
    number = st.sampled_from([0, 1, 0x7FFF, 0x8000, 0xFFFF, 0x00FF]) | word
    out = [0x2000 | 7 << 9 | DATA & 255, 0x3000 | 7 << 9 | DATA >> 8]
    for r in range(1, 7):
        v = draw(number)
        out += [0x2000 | r << 9 | v & 255, 0x3000 | r << 9 | v >> 8]
    out += [0x2000 | 1 << 9 | draw(st.integers(1, 3)), 0x5000 | 1 << 9 | 7 << 6 | 31]       # rounds, at DATA + 31
    start, blocks = len(out), []                                        # a jump goes over whole blocks
    for _ in range(draw(st.integers(20, 30))):
        op = draw(st.sampled_from([0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 4, 5, 5, 5, 6, 7, 8, 8, 9, 10, 12, 13, 14, 14]))
        rd, skip = draw(reg) << 9, draw(st.sampled_from([0, 0, 1, 1, 2, 3]))
        if op == 0:
            blocks.append([rd | draw(any_register) << 6 | draw(st.integers(0, 7))])
        elif op == 1:
            blocks.append([0x1000 | rd | draw(any_register) << 6 | draw(st.integers(0, 63))])
        elif op in (4, 5):
            blocks.append([op << 12 | rd | 7 << 6 | draw(st.integers(0, 63).filter(lambda n: n != 31))])
        elif op in (6, 7):
            blocks.append([op << 12 | rd | draw(st.sampled_from(list(SETTINGS)))])
        elif op == 8:
            blocks.append([(0x8000 | draw(st.integers(0, 6)) << 8, skip)])
        elif op == 9:
            blocks.append([(0x9000 | rd, skip)])                        # leaves the address after it in rd
        elif op == 10:
            blocks.append([(0x2000 | 6 << 9, skip), 0xA000 | 6 << 6])
        else:
            blocks.append([op << 12 | rd | draw(st.integers(0, 255))])
    for _ in range(draw(st.integers(0, 2))):                            # writes an LDI over an instruction just ahead of it
        rd, gap = draw(reg), draw(st.integers(0, 3))
        blocks.insert(draw(st.integers(0, len(blocks))), [0x2000 | 5 << 9 | draw(st.integers(0, 255)), 0x3000 | 5 << 9 | 0x20 | rd << 1,
                                                          (0x2000 | 6 << 9, None, 2 + gap), 0x5000 | 5 << 9 | 6 << 6] + [0xF000] * (gap + 1))
    at = [start]
    for b in blocks:
        at.append(at[-1] + len(b))
    for k, b in enumerate(blocks):
        for w in b:
            if isinstance(w, tuple):
                target = len(out) + w[2] if w[1] is None else at[min(k + 1 + w[1], len(blocks))]
                w = w[0] | (target - len(out) - 1 if w[0] >> 12 == 8 else target)
            out.append(w)
    out += [0x4000 | 5 << 9 | 7 << 6 | 31, 0x1000 | 5 << 9 | 5 << 6 | 63, 0x5000 | 5 << 9 | 7 << 6 | 31]      # one round less
    out.append(0x8200 | start - len(out) - 1 & 255)
    out += SHOW + [0xF001]
    assert len(out) <= 128
    return out


def interpret(memory, limit=5000):
    """What docs/architecture.md section 6 says a program does, one instruction at a time. Changes `memory`; returns the ports."""
    r, ports, pc, z, c, n = [0] * 8, dict.fromkeys(SETTINGS, 0), 0, 0, 0, 0
    for _ in range(limit):
        w, pc = memory[pc], pc + 1
        op, rd, rs, i8 = w >> 12, w >> 9 & 7, w >> 6 & 7, w & 255
        a, b, s6, v, flags, carry = r[rd], r[rs], (w & 31) - (w & 32), None, False, None
        if op == 0:
            v, flags = [a + b, a - b, a & b, a | b, a ^ b, a << (b & 15), a >> (b & 15), b][w & 7], True
            carry = v if w & 7 < 2 else None
        elif op == 1:
            v = carry = b + (s6 & 0xFFFF)
            flags = True
        elif op == 2:
            v = i8
        elif op == 3:
            v = i8 << 8 | a & 255
        elif op == 4:
            v, flags = memory[b + s6 & 511], True
        elif op == 5:
            memory[b + s6 & 511] = a
        elif op == 6:
            v, flags = ports[i8], True
        elif op == 7:
            ports[i8] = a & SETTINGS[i8]
        elif op == 8:
            pc += (i8 - (i8 >> 7 << 8)) * [1, z, 1 - z, c, 1 - c, n, 1 - n][w >> 8 & 15]
        elif op == 9:
            v, pc = pc, w & 511
        elif op == 10:
            pc = b & 511
        elif op == 12:
            carry, z, n = a - i8, int(a == i8), (a - i8) >> 15 & 1
        elif op == 13:
            v, flags = a & i8, True
        elif op == 14:
            v, flags = a >> (w & 15) if w & 16 else a << (w & 15), True
        elif w & 1:
            return ports
        if carry is not None:
            c = carry >> 16 & 1
        if flags:
            z, n = int(v & 0xFFFF == 0), v >> 15 & 1
        if v is not None and rd:
            r[rd] = v & 0xFFFF
    raise AssertionError("the program has no end")


class Alone(Pair):
    """The chip without the model: only its answers count."""

    def __init__(self, half=2):
        self.chip, self.half = Sim(CHIP, TOP), half
        self.chip.ena, self.chip.uio_in, self.spi = 1, 255, 1 << 6
        self.clock(0, 4)
        self.clock(n=4)

    def clock(self, rst_n=1, n=1):
        self.chip.ui_in, self.chip.rst_n = self.spi, rst_n
        self.chip.clocks(n)


@given(calculation(), st.lists(word, min_size=64, max_size=64))
@settings(max_examples=examples(400))
def test_calculations(program, data):
    """The byte-engine's own work beside a plain interpreter, also with fetch ahead switched on: other timing, same results."""
    memory = [0] * 512
    memory[:len(program)], memory[DATA - 32:DATA + 32] = program, data
    ports = interpret(memory)
    for fast in range(1 + AHEAD):
        p = Alone()
        p.write(R.SRAM_BASE, program)
        p.write(R.SRAM_BASE + DATA - 32, data)
        p.write(R.glob(R.G_CTRL), [0x100 | 0x800 * fast])
        p.clock(n=3000)
        p.half = 4
        assert p.read(R.glob(R.BE_STAT), 1)[0] >> 9 == 0, f"fast={fast}: no end"
        assert p.read(R.SRAM_BASE + 128, 10) == memory[128:138], f"fast={fast}: registers and flags"
        assert p.read(R.SRAM_BASE + DATA - 32, 64) == memory[DATA - 32:DATA + 32], f"fast={fast}: memory"
        for a, v in ports.items():
            assert p.read(R.CSR_BASE + a, 1) == [v], f"fast={fast}: port {a:#x}"


@given(calculation(), st.lists(word, min_size=64, max_size=64), st.integers(0, 1500))
@settings(max_examples=examples(200))
def test_restart(program, data, stop):
    """A program that is stopped anywhere and reset leaves nothing in the registers and flags for the next one."""
    look = SHOW + [0xF001]
    memory = look + [0xAAAA] * (512 - len(look))
    interpret(memory)
    for fast in range(1 + AHEAD):
        p = Alone()
        p.write(R.SRAM_BASE, program)
        p.write(R.SRAM_BASE + DATA - 32, data)
        p.write(R.glob(R.G_CTRL), [0x100 | 0x800 * fast])
        p.clock(n=1 + stop)
        p.write(R.glob(R.G_CTRL), [0x600])
        p.write(R.SRAM_BASE, look)
        p.write(R.SRAM_BASE + 128, [0xAAAA] * 10)
        p.write(R.glob(R.G_CTRL), [0x100])
        p.clock(n=500)
        p.half = 4
        assert p.read(R.SRAM_BASE + 128, 10) == memory[128:138], f"fast={fast}: registers and flags after a restart"


@st.composite
def busy_board(draw):
    """One engine whose words, messages and lanes really move, so that guards and feeder have something to do."""
    timing = draw(st.integers(0, 1)) << 8
    lanes = st.integers(0, 3)
    sent = st.builds(lambda lane, side: 2 << 13 | timing | side << 11 | lane << 6, lanes, lanes)
    level = st.builds(lambda lane, value: 2 << 13 | timing | lane << 6 | (2 + value) << 4, lanes, st.integers(0, 1))     # source 2: 1, 3: reflex
    heard = st.builds(lambda a: 3 << 13 | timing | a, st.integers(0, 255))
    ends = st.builds(lambda what, whose: 6 << 13 | what << 4 | whose, st.sampled_from([8, 8, 9, 9, 1, 2, 4]), st.integers(1, 3))
    program = draw(st.lists(sent | heard | sent | heard | level | ends | bit_instruction(), min_size=4, max_size=12))
    top = len(program) - 1
    bits = draw(st.integers(1, 6)), draw(st.integers(1, 6))
    settings_ = {R.E_WRAP: top, R.E_DIV_INT: draw(st.integers(0, 2)), R.E_LANECFG: draw(st.just(0x8888) | word.map(lambda v: v | 0x8888) | word),
                 R.E_SHIFT: R.shift_cfg(*bits, *[draw(st.booleans()) for _ in range(2)])}
    hold, ring = draw(st.sampled_from([0x2000, 0x2000, 0])), st.integers(0, 7).map(lambda n: n << 4)
    at, count = st.integers(0, 511), st.integers(1, 40)
    out = (hold | 0x80 | draw(st.sampled_from([0, 8])) | draw(ring), draw(at), draw(count))
    into = (hold | 0x84 | draw(st.sampled_from([8, 8, 0])) | draw(ring), draw(at), draw(count))
    if draw(st.integers(0, 3)) == 0:                                    # what is heard is an address
        into = (0x480 | draw(st.sampled_from([0, 8])) | draw(ring), draw(at), draw(count))
    pin = st.integers(16, 20) | st.integers(16, 20) | st.integers(0, 4)     # ui, or the engine's own pins
    guard = draw(pin) | draw(st.integers(0, 1)) << 5 | 1 << 6 | draw(st.integers(0, 3)) << 7 | draw(st.integers(1, 15)) << 12
    steps = draw(st.lists(st.tuples(st.integers(5, 80), st.integers(0, 31), st.integers(0, 255) | st.just(0),
                                    st.sampled_from([0xB4, 0xC0, 0xC1, 0xC3, 0xC4, 0xC5, 0xC7] + [None] * 14)), min_size=4, max_size=20))
    return dict(engine=draw(st.integers(0, 3)), program=program, settings=settings_, sources=draw(st.lists(pin, min_size=4, max_size=4)),
                channels=(out, into), guard=guard, steps=steps, memory=draw(st.lists(word, min_size=8, max_size=8)))


@given(busy_board())
@settings(max_examples=examples(100))
def test_parts(b):
    """The parts that v0.1 does not have, in use: guards, the feeder with KEEP and UNDO, lookups."""
    p, e = Pair(half=2), b["engine"]
    p.write(R.BANK_BASE + 32 * e, b["program"])
    for reg, v in b["settings"].items():
        p.write(R.eng(e, reg), [v])
    s = b["sources"]
    p.write(R.eng(e, R.E_LANEIN0), [s[0] | s[1] << 8, s[2] | s[3] << 8])
    p.write(R.glob(R.G_PINSEL), [R.pinsel(e, n) for n in range(4)])
    p.write(R.glob(R.GUARD + e), [b["guard"]])
    if EXTRAS:
        for ch, (how, at, count) in enumerate(b["channels"]):
            p.write(R.SRAM_BASE + at, b["memory"][:512 - at])
            p.write(R.glob(0xC1 + 4 * ch), [at, count])
            p.write(R.glob(0xC0 + 4 * ch), [how | e])
    p.write(R.glob(R.G_CTRL), [1 << e])
    for clocks, ui, low, seen in b["steps"]:
        p.ui, p.low = ui, low
        p.clock(n=clocks)
        if not EXTRAS:
            p.write(R.eng(e, R.E_TXFIFO), b["memory"][:1])
        if seen:                                                        # compared on the pins, like all else
            p.half = 4
            p.read(R.glob(seen if seen != 0xB4 else R.GUARD + e), 1)
            p.half = 2
    p.write(R.glob(R.G_CTRL), [1 << e + 4])
    p.half = 4
    if EXTRAS:
        for a in (0xC1, 0xC3, 0xC5, 0xC7):
            p.read(R.glob(a), 1)
        p.read(R.SRAM_BASE + b["channels"][1][1], min(12, 512 - b["channels"][1][1]))


@given(st.integers(0, 3), st.lists(word, min_size=8, max_size=16), word, st.integers(0, 12), st.integers(2, 4))
@settings(max_examples=examples(30))
def test_two_writers(engine, words, first, wait, half):
    """The byte-engine and the host fill the same program store at once, so that some of their writes fall on
    neighbouring clocks. Each must land in its own word with its own data. At the end both write the same four words."""
    p, base = Pair(half), R.BANK_BASE + 32 * engine
    p.write(R.SRAM_BASE, basm(f"""
        li   r1, {base}
        li   r2, {first}
again:  st   r2, [r1+0]
        st   r2, [r1+1]
        xor  r2, r1
        st   r2, [r1+2]
        st   r2, [r1+3]
        addi r2, r2, 7
        b    again
""")[0])
    p.write(R.glob(R.G_CTRL), [0x100])
    p.clock(n=20 + wait)
    p.write(base + 16, words)
    p.write(base, words[:4])                                            # the same words: the later clock wins
    p.write(R.glob(R.G_CTRL), [0x200])
    p.clock(n=20)
    p.half = 4
    assert p.read(base + 16, len(words)) == words
    p.read(base, 4)                                                     # the model knows what the byte-engine wrote


@given(st.lists(word, min_size=1, max_size=4), word, st.integers(2, 4),
       st.lists(st.tuples(st.lists(word, max_size=6), st.integers(0, 6), st.integers(0, 120)), min_size=2, max_size=6))
@settings(max_examples=examples(30))
def test_mailboxes(first, key, half, steps):
    """The byte-engine takes each word out of its mailbox, changes it and sends it back, while the host writes and reads in
    bursts of any length, also into a full mailbox and from an empty one."""
    p = Pair(half)
    p.write(R.SRAM_BASE, basm(f"""
        li   r4, {key}
again:  in   r1, {R.MBOX_STAT}
        andi r1, 0x40
        beq  again
        in   r2, {R.MBOX}
        xor  r2, r4
room:   in   r3, {R.MBOX_STAT}
        andi r3, 0x20
        bne  room
        out  r2, {R.MBOX}
        b    again
""")[0])
    p.write(R.glob(R.G_CTRL), [0x100])
    for w in first:
        p.write(R.glob(R.MBOX), [w])
    p.clock(n=400)
    p.half = 4
    assert p.read(R.glob(R.MBOX_STAT), 1) == [len(first) << 3 | 0x80]
    assert [p.read(R.glob(R.MBOX), 1)[0] for _ in first] == [w ^ key for w in first]
    for words, take, wait in steps:
        p.half = half
        for w in words:
            p.write(R.glob(R.MBOX), [w])
        p.clock(n=1 + wait)
        p.half = 4
        for _ in range(take):
            p.read(R.glob(R.MBOX), 1)
        p.read(R.glob(R.MBOX_STAT), 1)


@given(st.lists(st.tuples(st.integers(0, 15), st.integers(0, 15), st.sampled_from([0, 1, 1, 2, 3, 4, 5, 5]), st.integers(0, 90)),
                min_size=3, max_size=10), st.integers(2, 4))
@settings(max_examples=examples(60))
def test_start_stop(steps, half):
    """Engines and the byte-engine started, stopped, halted by themselves and restarted in any order, with the state read back
    each time. The byte-engine adds 1 to a word, halts, adds 16 when it is started again, and begins anew."""
    p = Pair(half)
    for e in range(4):
        p.write(R.BANK_BASE + 32 * e, [0])                              # jumps to itself
    p.write(R.SRAM_BASE, basm("""
        ldi  r7, 128
again:  ld   r1, [r7+0]
        addi r1, r1, 1
        st   r1, [r7+0]
        halt
        ld   r1, [r7+0]
        addi r1, r1, 16
        st   r1, [r7+0]
        b    again
""")[0])
    p.write(R.SRAM_BASE + 128, [0])
    for start, stop, byte, wait in steps:                               # byte: 1 run, 2 stop, 4 reset
        p.half = half
        p.write(R.glob(R.G_CTRL), [start | stop << 4 | byte << 8])
        p.clock(n=1 + wait)
        p.half = 4
        p.read(R.glob(R.G_CTRL), 1)
        p.read(R.glob(R.BE_STAT), 1)
        p.read(R.SRAM_BASE + 128, 1)


@given(st.lists(st.tuples(st.lists(bit_instruction(), min_size=1, max_size=12), engine_settings()), min_size=1, max_size=2), st.integers(0, 3),
       st.lists(st.tuples(st.integers(0, 60), st.integers(0, 1), st.integers(0, 11), st.lists(bit_instruction(), min_size=1, max_size=6),
                          st.integers(0, 31), st.none() | word), min_size=1, max_size=10), st.integers(2, 4))
@settings(max_examples=examples(100))
def test_new_programs(engines, first, steps, half):
    """The host writes other instructions into engines while they run, also into the word that is being executed."""
    p = Pair(half, chip=FLOPS)
    for k, (program, config) in enumerate(engines):
        e = (first + k) % 4
        p.write(R.BANK_BASE + 32 * e, program + [0xE000] * (12 - len(program)))
        for reg, v in config.items():
            p.write(R.eng(e, reg), [v])
        for lane in range(4):
            p.write(R.glob(R.G_PINSEL + 4 * k + lane), [R.pinsel(e, lane)])
    p.write(R.glob(R.G_CTRL), [sum(1 << (first + k) % 4 for k in range(len(engines)))])
    for wait, k, at, words, low, send in steps:
        e, p.low = (first + k % len(engines)) % 4, low
        if send is not None:
            p.write(R.eng(e, R.E_TXFIFO), [send])
        p.clock(n=1 + wait)
        p.write(R.BANK_BASE + 32 * e + at, words)
    p.clock(n=40)
    p.half = 4
    for k in range(len(engines)):
        p.read(R.eng((first + k) % 4, R.E_STATUS), 1)
        p.read(R.eng((first + k) % 4, R.E_RXFIFO), 1)


if __name__ == "__main__":
    pytest.main([__file__, "-x", "-q"])
