"""SGPIO controller for four drives. Engine 0 runs the wires, the byte-engine keeps the frames coming, the host only hands over contents and looks at one word of memory."""
import os
from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

HERE = os.path.dirname(os.path.abspath(__file__))


def text(name):
    with open(os.path.join(HERE, name)) as f:
        return f.read()


PINS = {"SCLOCK": "uio0", "SLOAD": "uio1", "SDATAOUT": "uio2", "SDATAIN": "ui0"}
WIRE = assemble(text("wire.bit"))
CODE, _ = byte_assemble(text("frames.byte"))
RESULT = 0x101


def load(host):
    host.write(R.SRAM_BASE, CODE)
    host.write(RESULT - 1, [0, 0])
    host.setup_engine(0, WIRE, div=77, shift=R.shift_cfg(tx_bits=12, rx_bits=12, tx_lsb=True, rx_lsb=True, autopull=True, autopush=True),
                      lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}, 2: {"od"}}), lanein1=R.lane_in(0, R.ui(0)))
    host.write(R.glob(R.G_PINSEL) + R.uio(0), [R.pinsel(0, 0), R.pinsel(0, 1), R.pinsel(0, 2)])
    host.write(R.glob(R.G_CTRL), 1 | 1 << 10 | 1 << 8)          # engine 0, and the byte-engine from address 0


def contents(lamps, pattern):
    """The 24 bits of a frame in the order of the wire.bit program: two words of 12 bits, the second marked"""
    sload = pattern | 1 << 11
    sdata = lamps[0] | lamps[1] << 3 | lamps[2] << 6 | lamps[3] << 9
    both = sum((sdata >> i & 1) << 2 * i | (sload >> i & 1) << 2 * i + 1 for i in range(12))
    return both & 0xFFF, both >> 12 | 0x8000


def do(host, command, *args):
    if command in ("start", "set_outputs"):
        for word in contents(*args):
            host.write(R.glob(R.MBOX), word)
        return None
    if command == "read_inputs":
        w = host.read(RESULT)
        return [w >> i & 7 for i in (0, 3, 6, 9)] if w & 0x8000 else None
    raise ValueError(command)
