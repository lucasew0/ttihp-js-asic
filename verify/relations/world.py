"""A chip and everything around it, described so that it can be turned, moved, slowed down or mirrored.

A `World` says what stands in which engine, what drives which pin and what the outside does and when. `run` plays it on the
Verilog and returns everything that can be seen: every clock of every pin, then the engines' registers and queues. The
relations in test_relations.py change a World and say how the result must change with it. Nothing here knows what a program
means, and no model of the chip is asked."""

from dataclasses import dataclass, field, replace

from braavos import regs as R
from design import CHIP, TOP
from lib.sim import Sim

JMP, WAIT, OUT, IN, SET, LD, CTL, NOP = range(8)
CS, SCK, SI = 1 << 6, 1 << 7, 1 << 5


@dataclass
class Engine:
    program: list                                               # 13 words, the last one a jump to the first, so that nothing leaves them
    regs: dict                                                  # {offset: value}
    sources: list                                               # which input each lane sees, 0-20
    words: list = field(default_factory=list)                   # put in the TX queue before the start


@dataclass
class World:
    engines: dict                                               # {place: Engine}
    pins: dict                                                  # {pin 0-13: (place, lane)}
    outside: list                                               # [(clocks, uio levels, ui levels)]; uio where the chip lets go
    wait: int = 0                                               # clocks before the start
    at: int = 0                                                 # first address of each program
    extra: list = field(default_factory=list)                   # [(address, words)] written before the start


@dataclass
class Seen:
    wires: list                                                 # each clock: (uio out where driven, uio driven, uo[5:0])
    state: dict                                                 # {place: what its registers and its RX queue say}


class Board:
    def __init__(self, half=2):
        self.chip, self.half = Sim(CHIP, TOP), half
        self.chip.ena, self.spi, self.ui, self.uio = 1, CS, 0, 255
        self.log = None
        for _ in range(4):
            self.clock(rst_n=0)
        self.clock(4)

    def clock(self, n=1, rst_n=1):
        c = self.chip
        for _ in range(n):
            out, oe = c.uio_out, c.uio_oe
            if self.log is not None:
                self.log.append((out & oe, oe, c.uo_out & 63))
            c.uio_in, c.ui_in, c.rst_n = out & oe | self.uio & ~oe & 255, self.spi | self.ui, rst_n
            c.clock()

    def transfer(self, data):
        self.spi, out = 0, []
        self.clock(self.half)
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                self.spi = SI * (byte >> i & 1)
                self.clock(self.half)
                v = v << 1 | self.chip.uo_out >> 7
                self.spi |= SCK
                self.clock(self.half)
                self.spi &= ~SCK
            out.append(v)
        self.clock(self.half)
        self.spi = CS
        self.clock(self.half)
        return out

    def write(self, addr, *words):
        self.transfer([2, addr >> 8, addr & 255] + [b for w in words for b in (w >> 8, w & 255)])

    def read(self, addr, n=1):
        d = self.transfer([3, addr >> 8, addr & 255, 0] + [0] * (2 * n))[4:]
        return [d[2 * i] << 8 | d[2 * i + 1] for i in range(n)]


def load(board, w):
    """Everything but the start. As many clocks for every world of the same shape."""
    b = board
    for place, e in sorted(w.engines.items()):
        b.write(R.BANK_BASE + 32 * place + w.at, *e.program)
        for reg, v in e.regs.items():
            b.write(R.eng(place, reg), v)
        s = e.sources
        b.write(R.eng(place, R.E_LANEIN0), s[0] | s[1] << 8, s[2] | s[3] << 8)
        for word in e.words:
            b.write(R.eng(place, R.E_TXFIFO), word)
    b.write(R.glob(R.G_PINSEL), *[R.pinsel(*w.pins[p]) if p in w.pins else 0 for p in range(14)])
    for addr, words in w.extra:
        b.write(addr, *words)


def run(w, board=None):
    b = board or Board()
    b.uio, b.ui = w.outside[0][1:]
    load(b, w)
    b.clock(w.wait)
    b.log = []
    b.write(R.glob(R.G_CTRL), sum(1 << p for p in w.engines))
    for clocks, uio, ui in w.outside:
        b.uio, b.ui = uio, ui
        b.clock(clocks)
    b.write(R.glob(R.G_CTRL), 0xF0)
    wires, b.log, b.half = b.log, None, 4
    state = {}
    for place in w.engines:
        at = R.eng(place, 0)
        state[place] = dict(zip(("status", "sending", "flags", "pc", "y", "lanes"),
                                b.read(at + R.E_STATUS, 2) + b.read(at + R.E_FLAGS, 2) + b.read(at + R.E_YCNT, 2)),
                            words=[b.read(at + R.E_RXFIFO)[0] for _ in range(4)])               # a burst takes only one out
        del state[place]["words"][state[place]["status"] >> 11 & 7:]                            # (an empty queue gives a word that says nothing)
    return Seen(wires, state)


# ---------------------------------------------------------------------------------------------
# Changes of a world
# ---------------------------------------------------------------------------------------------
def move_bits(v, where):
    """Bit i of v at place where[i]"""
    return sum((v >> i & 1) << to for i, to in enumerate(where))


def turn_lanes(e, lanes):
    """The same engine with its four lanes renamed: lane i is now lanes[i]."""
    def instr(w):
        op = w >> 13
        if op == JMP and w >> 8 & 15 == 3 or op in (OUT, IN):
            return w & ~0xC0 | lanes[w >> 6 & 3] << 6
        if op == WAIT and w & 15 < 2:
            return w & ~0x30 | lanes[w >> 4 & 3] << 4
        if op == SET:
            return w & 0xFF00 | move_bits(w >> 4 & 15, lanes) << 4 | move_bits(w & 15, lanes)
        return w
    regs = dict(e.regs)
    if R.E_LANECFG in regs:
        regs[R.E_LANECFG] = sum((regs[R.E_LANECFG] >> 4 * i & 15) << 4 * to for i, to in enumerate(lanes))
    regs[R.E_SSCFG] = regs[R.E_SSCFG] & ~3 | lanes[regs[R.E_SSCFG] & 3]
    regs[R.E_CODE] = regs[R.E_CODE] & ~0x3000 | lanes[regs[R.E_CODE] >> 12 & 3] << 12
    sources = [0] * 4
    for i, to in enumerate(lanes):
        sources[to] = e.sources[i]
    return replace(e, program=[instr(x) for x in e.program], regs=regs, sources=sources)


def move_program(e, by):
    """The registers and jumps of a program that stands `by` words later in the store."""
    program = [w & ~63 | (w & 63) + by if w >> 13 == JMP else w for w in e.program]
    wrap = e.regs[R.E_WRAP]
    return replace(e, program=program, regs={**e.regs, R.E_WRAP: wrap + by * 0x101, R.E_START: e.regs.get(R.E_START, 0) + by})
