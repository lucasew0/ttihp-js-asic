"""The chip as a flash memory: command 03, 24 address bits, then words for as long as the reader goes on.

One engine and one lookup channel; the byte-engine does nothing. The question leaves one address bit early and names a 16-bit word; if that
last bit is 1, the first 8 bits are thrown away. Other commands are ignored until chip select goes up."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

from device import CS, ENDLESS, FEED, LOOK, MISO, MOSI, RUN, SCK, assemble, ring  # noqa: E402
from lib.board import R  # noqa: E402

READ = 0x03
THROW = f"        out l{CS} tsr\n" * 8            # lane 2 has no pin
PROGRAM = f"""
start:  clr reflex rx
        wait low l{CS}
        ld x 7
c:      wait rise l{SCK}
        in l{MOSI}
        jmp x-- c
        jmp !reflex other
        ld x 22
a:      wait rise l{SCK}
        in l{MOSI}
        jmp x-- a
        push
        wait rise l{SCK}
        jmp pin l{MOSI} odd
        pull block
.wrap_target
bit:    out l{MISO} tsr
high:   jmp pin l{CS} start
        jmp pin l{SCK} high
low:    jmp pin l{CS} start
        jmp !pin l{SCK} low
.wrap
odd:    pull block
{THROW}        jmp bit
other:  wait high l{CS}
        jmp start
"""


def setup(board, words, base=0, engine=0, pins=(0, 1, 2), miso=0, channel=0):
    """`words`: 4 to 512 words of memory, first byte in the upper half. `pins`: ui numbers of clock, data in and chip select; `miso`: a uo number. `channel`: 0 or 2; the one after it sends what follows the first word."""
    board.write(R.SRAM_BASE + base, words)
    board.setup_engine(engine, assemble(PROGRAM), div=1, shift=R.shift_cfg(tx_bits=16, rx_bits=0, tx_lsb=False, rx_lsb=False, autopull=True, autopush=False),
                       lanecfg=R.lane_cfg({MISO: {"oe"}}), lanein0=R.lane_in(R.ui(pins[0]), R.ui(pins[1])), lanein1=R.lane_in(R.ui(pins[2]), 31))
    board.write(R.eng(engine, R.E_REFLEX), [0xFF00 | READ, 0x80 | 8])
    board.write(R.glob(R.G_PINSEL) + R.uo(miso), R.pinsel(engine, MISO))
    board.write(R.glob(FEED + 4 * channel + 1), base)
    board.write(R.glob(FEED + 4 * channel), LOOK | RUN | ENDLESS | ring(len(words)) << 4 | engine | engine << 11)
