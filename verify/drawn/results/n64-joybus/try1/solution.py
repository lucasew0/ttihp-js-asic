"""An N64 controller without a pak on the Joybus wire (TASK.md). Engine 0 owns the wire, the byte-engine picks the answer."""
import os

from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = {"DATA": "uio0"}


def _read(name):
    with open(os.path.join(HERE, name)) as f:
        return f.read()


CODE, SYMBOLS = byte_assemble(_read("joybus.byte"))
STATE = R.SRAM_BASE + SYMBOLS["state"]


def load(host):
    host.write(R.SRAM_BASE, CODE)               # with the state: nothing pressed, stick at 0, 0
    host.setup_engine(0, assemble(_read("joybus.bit")), div=12,
                      shift=R.shift_cfg(tx_bits=8, rx_bits=8, tx_lsb=False, rx_lsb=False, autopull=False, autopush=False),
                      lanecfg=R.lane_cfg({0: {"od", "oe"}}),
                      lanein0=R.lane_in(R.uio(0)))
    host.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(0, 0))
    host.write(R.glob(R.G_CTRL), 0x0101)        # engine 0 and the byte-engine


def do(host, command, *args):
    if command != "set_state":
        raise ValueError(command)
    buttons, x, y = args
    host.write(STATE, [buttons >> 8 & 0xFF, buttons & 0xFF, x & 0xFF, y & 0xFF])
