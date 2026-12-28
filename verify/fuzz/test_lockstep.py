"""Random programs, settings and pin activity: the Verilog and the golden model in step, every clock.

When they part, Hypothesis shrinks the case: fewer instructions, fewer settings, fewer clocks, until
nothing can be left out, and prints it."""

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from braavos import regs as R
from braavos.byteasm import assemble as basm
from design import AHEAD, CHIP, ENGINE, HAS_TWINS, FIXES, SEARCH, TOP, examples
from lib.sim import Sim
from model.chip import Chip
from model.engine import Engine, Fifos
from model.parts import Fifo

# ---------------------------------------------------------------------------------------------
# What to try
# ---------------------------------------------------------------------------------------------
word = st.integers(0, 0xFFFF)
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
    for n in ("csr_we", "csr_re", "csr_addr", "csr_wdata", "g_start", "g_stop", "instr", "lane_in", "tx_sum", "rx_sum"):
        setattr(s, n, 0)
    s.rst = 1
    s.clock()
    s.rst = 0

    def clock(wires, write=None, start=0, reading=11, pop=False, sums=0):
        out, oe = m.lane_out()
        level = (out & oe) | (oe ^ 15)
        wires = (wires & ~loop & 15) | (level & loop)
        instr = program[m.s.pc] if m.s.pc < len(program) else 0xE000
        s.instr, s.lane_in, s.g_start, s.tx_sum, s.rx_sum = instr, wires, start, sums & 1, sums >> 1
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

    def __init__(self, half=3):
        self.chip, self.model, self.half = Sim(CHIP, TOP), Chip(FIXES, SEARCH, AHEAD), half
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
            port = draw(st.sampled_from([0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x2C, 0x2D, 0x90, 0x95, 0x97, 0xA7, 0xB0, 0xB1, 0xB2, 0xB8] + list(range(0xC0, 0xD0))))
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
    for ch, (run, how, at, n) in b["feeder"].items():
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


if __name__ == "__main__":
    pytest.main([__file__, "-x", "-q"])
