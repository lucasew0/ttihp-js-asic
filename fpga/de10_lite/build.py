"""Write boot.hex: the host SPI traffic that turns the chip into a reader of the ADXL345, and behind it the one for the counting demo,
which is the sensor of demos/1-spec-to-wire with its times set for 25 MHz.

    python fpga/de10_lite/build.py        (needed only after a change to the programs below)"""

import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "sw"))

from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

# SPI mode 3: the clock rests high, data moves when it falls and is read when it rises. CS stays low as
# long as words are queued. The word that goes out brings 16 bits back.
SPI = """
        set l0=1 l3=1
.wrap_target
        wait txavail
        set l3=0 [1]
word:   pull
        ld x 15
bit:    out l1 tsr side 0 [3]
        in l2 side 1 [2]
        jmp x-- bit
        jmp txavail word
        set l3=1 [7]
.wrap
"""

# ADXL345 data sheet: bit 7 of the first byte is read, bit 6 more than one byte. 0x00 DEVID, 0x2D POWER_CTL
# (8 = measure), 0x31 DATA_FORMAT (8 = full resolution, 1 g = 256), 0x32 on: X, Y, Z, low byte first.
SENSOR = """
TX   = 0x0C
RX   = 0x0D
MBOX = 0xB0
        li   r1, 0x8000         ; who are you?
        jal  r7, one
        andi r1, 0xFF
        out  r1, MBOX
        li   r1, 0x3108
        jal  r7, one
        li   r1, 0x2D08
        jal  r7, one
loop:   waitev 0x80             ; every 65536 clocks
        li   r1, 0xF200         ; read from 0x32: X low
        out  r1, TX
        ldi  r1, 0
        out  r1, TX             ; X high, Y low
        out  r1, TX             ; Y high, Z low
        waitev 0x01
        in   r1, RX
        waitev 0x01
        in   r2, RX
        waitev 0x01
        in   r3, RX
        andi r1, 0xFF
        mov  r4, r2
        shri r4, 8
        shli r4, 8
        or   r1, r4
        out  r1, MBOX           ; X
        andi r2, 0xFF
        shri r3, 8
        shli r3, 8
        or   r2, r3
        out  r2, MBOX           ; Y
        b    loop
one:    out  r1, TX             ; one word there and back, then a pause with CS high
        waitev 0x01
        in   r1, RX
        ldi  r2, 60
gap:    addi r2, r2, -1
        bne  gap
        ret
"""


def transfers():
    """[(address, words)] in the order in which the host writes them."""
    spi, (code, _) = assemble(SPI), basm(SENSOR)
    out = [(R.BANK_BASE, spi.words),
           (R.eng(0, R.E_START), [spi.start, spi.wrap_target << 8 | spi.wrap, 2, 0,          # 12 to 14 clocks per bit: 2 MHz
                                  R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False, autopull=False),
                                  0, R.lane_cfg({0: {"oe"}, 1: {"oe"}, 3: {"oe"}}), 0, R.lane_in(R.ui(0)), 0]),
           (R.SRAM_BASE, code)]
    out += [(R.glob(R.G_PINSEL) + R.uo(p), [R.pinsel(0, lane)]) for p, lane in ((3, 3), (1, 0), (2, 1))]
    return out + [(R.glob(R.G_CTRL), [0x101])]


DELAY = 1                               # rounds of the wait before an answer: 8 to 12 us are allowed


def counting(delay=DELAY, **change):
    """The Loft bus sensor. A tick of 0.25 us is 6.25 clocks here"""
    spec = importlib.util.spec_from_file_location("loft", os.path.join(HERE, "../../demos/1-spec-to-wire/run.py"))
    loft = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loft)
    code = loft.swap(change.pop("code", loft.BYTES), "ldi  r1, 25", f"ldi  r1, {delay}")
    out = loft.transfers(code=code, tick=6, **change)
    start = next(words for addr, words in out if addr == R.eng(0, R.E_START))
    start[3] = 64                       # the quarter of a clock
    return out


def bytes_of(transfers):
    data = []
    for addr, words in transfers:
        b = [2, addr >> 8, addr & 255] + [x for w in words for x in (w >> 8, w & 255)]
        data += b[:-1] + [b[-1] | 0x100]
    return data


def main():
    first, second = bytes_of(transfers()), bytes_of(counting())
    data = first + second
    with open(os.path.join(HERE, "boot.hex"), "w") as f:
        f.write("".join(f"{b:03x}\n" for b in data))
    qsf = os.path.join(HERE, "braavos.qsf")
    if os.path.exists(qsf):
        text = open(qsf).read()
        text = re.sub(r"BOOT_LENGTH=\d+", f"BOOT_LENGTH={len(data)}", text)
        open(qsf, "w").write(re.sub(r"BOOT_SECOND=\d+", f"BOOT_SECOND={len(first)}", text))
    return len(data)


if __name__ == "__main__":
    print(main(), "bytes")
