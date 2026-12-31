"""Random programs, settings and pin activity: the Verilog and the golden model in step, every clock.

When they part, Hypothesis shrinks the case: fewer instructions, fewer settings, fewer clocks, until
nothing can be left out, and prints it."""

import os
import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from braavos import regs as R
from braavos.byteasm import assemble as basm
from design import CHIP, ENGINE, FIXES, GATES, TOP, examples
from lib.sim import Sim
from model.chip import Chip
from model.engine import Engine, Fifos
from model.parts import Fifo

# ---------------------------------------------------------------------------------------------
# What to try
# ---------------------------------------------------------------------------------------------
word = st.integers(0, 0xFFFF)
FLOPS = [f for f in CHIP if not f.endswith("braavos_store.v")] + [os.path.join(os.path.dirname(os.path.abspath(__file__)), "store_flops.v")]


@st.composite
def bit_instruction(draw):
    """Any instruction, with the useful ones more often than chance gives them."""
    op = draw(st.sampled_from([0, 1, 2, 2, 3, 3, 4, 5, 6, 6, 7]))
    if op == 0:
        return draw(st.integers(0, 10)) << 8 | draw(st.integers(0, 1)) << 12 | draw(st.integers(0, 3)) << 6 | draw(st.integers(0, 11))
    timing = draw(st.integers(0, 3)) << 11 | draw(st.sampled_from([0, 0, 0, 1, 2, 7])) << 8
    if op == 1:
        return 1 << 13 | timing | draw(st.integers(0, 15)) << 4 | draw(st.sampled_from([0, 0, 1, 1, 1, 2, 3, 4]))
    if op == 2:
        return 2 << 13 | timing | draw(st.integers(0, 3)) << 6 | draw(st.sampled_from([0, 0, 0, 1, 2, 3])) << 4 | draw(st.integers(0, 1)) << 3
    if op == 6:
        return 6 << 13 | timing | draw(st.sampled_from([0, 0, 1, 1, 2, 3, 4, 5, 6, 7])) << 4 | draw(st.integers(0, 15))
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
    write = st.tuples(st.sampled_from([12, 12, 12, 12, 14, 14, 15, 0, 6]), word)
    return draw(st.lists(st.tuples(st.integers(1, 12), st.integers(0, 15), st.none() | write,
                                   st.sampled_from([11, 13, 14, 15, 24, 25, 6]), st.booleans()), min_size=1, max_size=40))


@given(st.lists(bit_instruction(), min_size=1, max_size=12), engine_settings(), engine_actions(), st.integers(0, 15))
@settings(max_examples=examples(1500))
def test_bit_engine(program, config, actions, loop):
    """`loop`: lanes that read back their own output, like a pin does."""
    s, m, tx, rx = Sim(ENGINE, "braavos_bit_engine"), Engine(FIXES), Fifo(), Fifo()
    for n in ("csr_we", "csr_re", "csr_addr", "csr_wdata", "g_start", "g_stop", "instr", "lane_in"):
        setattr(s, n, 0)
    s.rst = 1
    s.clock()
    s.rst = 0

    def clock(wires, write=None, start=0, reading=11, pop=False):
        out, oe = m.lane_out()
        level = (out & oe) | (oe ^ 15)
        wires = (wires & ~loop & 15) | (level & loop)
        instr = program[m.s.pc] if m.s.pc < len(program) else 0xE000
        s.instr, s.lane_in, s.g_start = instr, wires, start
        s.csr_we, s.csr_re = int(write is not None), int(pop and write is None)
        s.csr_addr, s.csr_wdata = write or (reading, 0)
        s.settle()
        assert (s.pc_o, s.running) == (m.s.pc, m.s.run)
        assert (s.lane_out, s.lane_oe) == (out, oe), "pins"
        assert (s.rx_avail, s.tx_space, s.irq) == (int(rx.level > 0), int(tx.level < 4), m.s.irq)
        if write is None:
            assert s.csr_rdata == m.read(reading, tx.level, rx.level, rx.head), f"register {reading}"
        act = m.step(instr, wires, Fifos(tx.head, int(tx.level == 0), int(rx.level == 4)), int(write is not None),
                     *(write or (0, 0)), g_start=start)
        for name in ("tx_crc", "rx_crc"):
            v, b = getattr(act, name)
            assert getattr(s, name + "_v") == v and (not v or getattr(s, name + "_bit") == b), name
        assert (s.crc_init_tx, s.crc_init_rx) == (act.crc_init_tx, act.crc_init_rx)
        tx.step(write is not None and write[0] == 12, write and write[1], act.tx_pop)
        rx.step(act.rx_push, act.rx_data, pop and write is None and reading == 13)
        s.clock()

    for reg, v in config.items():
        clock(15, (reg, v))
    clock(15, start=1)
    for clocks, wires, write, reading, pop in actions:
        clock(wires, write, reading=reading, pop=pop)
        for _ in range(clocks - 1):
            clock(wires, reading=reading)


# ---------------------------------------------------------------------------------------------
# The whole chip, from its pins
# ---------------------------------------------------------------------------------------------
class Pair:
    """Chip and model on the same board: pulled-up bidirectional pins that the test can pull low."""

    def __init__(self, half=3, power=1, defines=(), chip=CHIP):
        if GATES:
            os.environ["VERIFY_POWERUP"] = str(power)
        self.chip, self.model, self.half = Sim(chip, TOP, defines), Chip(FIXES), half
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
            port = draw(st.sampled_from([0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x2C, 0x2D, 0x90, 0x95, 0x97, 0xA7, 0xB0, 0xB1, 0xB2, 0xB8]))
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
    return dict(power=draw(st.integers(1, 2**31 - 1)), engines=engines, first=draw(st.integers(0, 3)), pins=draw(st.dictionaries(st.integers(0, 13), st.integers(0, 31), max_size=6)),
                byte=draw(st.none() | byte_program()), registers=draw(st.lists(st.integers(0, 0xBF), min_size=6, max_size=6)),
                crc=draw(st.none() | st.tuples(st.integers(0, 0x7FF), word, word, word, word)),
                after=draw(st.lists(st.tuples(st.integers(1, 60), st.integers(0, 31), st.integers(0, 255), st.none() | word), max_size=12)))


@given(board())
@settings(max_examples=examples(150))
def test_chip(b):
    """One or two engines, the byte-engine, the CRC unit and the host at once."""
    run_board(Pair(half=2, power=b["power"]), b)


def run_board(p, b):
    for k, (program, config, sources) in enumerate(b["engines"]):
        e = (b["first"] + k) % 4
        p.write(R.BANK_BASE + 32 * e, program)
        for reg, v in config.items():
            p.write(R.eng(e, reg), [v])
        p.write(R.eng(e, R.E_LANEIN0), [sources[0] | sources[1] << 8, sources[2] | sources[3] << 8])
    for pin, sel in b["pins"].items():
        p.write(R.glob(R.G_PINSEL + pin), [sel])
    if b["crc"]:
        c = b["crc"]
        p.write(R.glob(R.CRC0), [c[0], c[1], c[2], c[3], c[4]])
    if b["byte"]:
        p.write(R.SRAM_BASE, b["byte"])
    p.write(R.glob(R.G_CTRL), [(0x100 if b["byte"] else 0) | sum(1 << (b["first"] + k) % 4 for k in range(len(b["engines"])))])
    e = b["first"]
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
    p.read(R.glob(R.CRC0 + 5), 2)
    if b.get("fifos", True):
        p.read(R.eng(e, R.E_RXFIFO), 1)
        p.read(R.glob(R.MBOX), 1)
    for a in b["registers"]:
        p.read(R.CSR_BASE + a, 1)
    if b["byte"]:
        p.write(R.glob(R.G_CTRL), [0x200])
        p.read(R.glob(R.BE_STAT), 1)
        assert p.read(R.SRAM_BASE + 128, 10) == p.model.ram[128:138]


@given(board(), st.integers(0, 2**32 - 1))
@settings(max_examples=examples(6))
@pytest.mark.skipif(not GATES, reason="only the finished gates start at random")
def test_dirty_start(b, fill):
    """All storage starts at random too. The host loads the SRAM and the program stores, then everything must go as
    usual. A read of an empty FIFO shows an old word, which nobody can know, so nothing here reads one."""
    p, rng = Pair(half=2, power=b["power"], defines=("RANDOM_MEM",)), random.Random(fill)
    p.write(R.SRAM_BASE, [rng.getrandbits(16) for _ in range(512)])
    p.write(R.BANK_BASE, [rng.getrandbits(16) for _ in range(128)])
    fifo = lambda a: a == 0xB0 or a < 0x80 and a & 31 in (R.E_TXFIFO, R.E_RXFIFO)
    b["registers"] = [a for a in b["registers"] if not fifo(a) and not fifo(a + 1)]     # the chip fetches one word ahead
    b["byte"] = b["byte"] and [w for w in b["byte"] if not (w >> 12 == 6 and fifo(w & 255))]
    run_board(p, b | dict(fifos=False))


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
@pytest.mark.skipif(bool(GATES), reason="Verilator shows a new word in a latch one clock early")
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
