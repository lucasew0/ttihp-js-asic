"""The chip as a sensor (address 5) on the Loft bus, wire on uio[0]."""
import os
from braavos import regs as R
from braavos.bitasm import assemble as bit
from braavos.byteasm import assemble as byte

HERE = os.path.dirname(os.path.abspath(__file__))
read = lambda name: open(os.path.join(HERE, name)).read()
WIRE = R.uio(0)


def engine(e, p, div, shift, lanecfg, lanein0):
    return [(R.BANK_BASE + e * R.STORE_WORDS, p.words),
            (R.eng(e, R.E_START), [p.start, p.wrap_target << 8 | p.wrap, div, 0, shift, 0, lanecfg, lanein0, 0, 0])]


def crc(base, engine, rx, init):
    # width 7, x^7 + x^3 + 1, follows the data bits of an engine
    return R.glob(base), [6 | 1 << 6 | engine << 7 | rx << 9, 0x09, 0, init, 0]


def transfers():
    shift = R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=False, rx_lsb=False, autopull=False, autopush=True)
    t = engine(0, bit(read("mine.bit")), 5, shift, R.lane_cfg({1: {"inv_in"}}), R.lane_in(WIRE, WIRE))
    t += engine(1, bit(read("mine_send.bit")), 15, shift, R.lane_cfg({0: {"od", "oe"}}), R.lane_in(WIRE))
    t += [crc(R.CRC0, 0, 1, 0b1111111), crc(R.CRC1, 1, 0, 0b0101010)]
    t += [(R.glob(R.G_PINSEL + WIRE), [R.pinsel(1, 0)])]
    t += [(R.SRAM_BASE, byte(read("mine.byte"))[0])]
    t += [(R.glob(R.G_CTRL), [0x0103])]         # engines 0 and 1 and the byte-engine
    return t
