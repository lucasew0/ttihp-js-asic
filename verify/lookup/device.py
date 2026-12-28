"""An SPI register device without software: the address that comes in goes straight to the chip's memory.

A channel of the feeder looks up what the engine has received. `late=0`: the whole address is the question, one register to a word of
memory. `late=1`: the question leaves one bit early and brings two registers, bit by bit in turn; the last bit picks a way through the program.
Two 16-bit registers are two words, so a 0 goes behind the question to make it a place in the table."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "bet")]

from bet import CS, MISO, MOSI, SCK, Device, basm, read, table  # noqa: E402,F401
from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

FEED = 0xC0
RUN, ENDLESS, LOOK = 0x80, 8, 0x400

BUSY = """
        li r1, 60
again:  ld r2, [r1+1]
        addi r2, r2, 1
        st r2, [r1+1]
        in r3, 0xB8
        out r3, 0xBF
        b again"""                      # a byte-engine that wants the bus all the time


def program(d, late):
    bits = d.lead + d.address - late
    if not late:
        return assemble(f"""
        .wrap_target
        wait fall l{CS}
        ld x {bits - 1}
a:      wait rise l{SCK}
        in l{MOSI}
        jmp x-- a
        ld x {d.data - 1}
b:      out l{MISO} tsr
        wait rise l{SCK}
        jmp x-- b
        .wrap""")
    return assemble(f"""
        .wrap_target
start:  wait fall l{CS}
        ld x {bits - 1}
a:      wait rise l{SCK}
        in l{MOSI}
        jmp x-- a
        {"in l3" if d.data == 16 else ""}
        ld x {d.data - 1}
        wait rise l{SCK}
        jmp pin l{MOSI} one
zero:   out l{MISO} tsr
        out l{CS} tsr
        wait rise l{SCK}
        jmp x-- zero
        jmp start
one:    out l{CS} tsr
        out l{MISO} tsr
        wait rise l{SCK}
        jmp x-- one
        .wrap""")


def ring(words):
    """The RING field for a table of so many words, a power of two from 4 to 512"""
    n = words.bit_length() - 1
    assert words == 1 << n and 2 <= n <= 9
    return n - 1 if n < 9 else 0


def device(d, late, registers, busy=False):
    assert len(registers) == 1 << d.address
    data = table(d, late, registers)
    each = max(1, (d.data << late) // 16)               # words to an answer
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = 1 << 2 | d.mode >> 1
    base = 0 if len(data) == 512 else len(data) if len(data) > 64 else 64
    b.write(R.SRAM_BASE + base, data)
    if busy:
        b.write(R.SRAM_BASE, basm(BUSY)[0])
    flip = {"inv_in"} if d.mode in (1, 2) else set()
    b.setup_engine(0, program(d, late), div=1, shift=R.shift_cfg(tx_bits=16 if late else d.data % 16, rx_bits=(d.lead + d.address - late + each - 1) % 16,
                   tx_lsb=False, rx_lsb=False, autopull=True, autopush=True), lanecfg=R.lane_cfg({SCK: flip, MISO: {"oe"}}),
                   lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2), R.ui(4)))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, MISO))
    b.write(R.glob(FEED + 1), [base, each])
    b.write(R.glob(FEED), LOOK | RUN | ring(len(data)) << 4)
    b.write(R.glob(R.G_CTRL), (0x100 if busy else 0) | 1)
    b.clock(50)
    return b


def fastest(d, late, rng, periods, tries=40, busy=False):
    registers = [rng.getrandbits(d.data) for _ in range(1 << d.address)]
    b, best = device(d, late, registers, busy), None
    for period in periods:
        for _ in range(tries):
            a = rng.randrange(1 << d.address)
            if read(b, d, a, period, rng, pause=300) != registers[a]:
                return best
        best = period
    return best
