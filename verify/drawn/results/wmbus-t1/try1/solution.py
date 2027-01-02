"""Wireless M-Bus T1 meter. Engine 0 shifts chips out at 100 000 a second, the byte-engine (frame.byte) makes them from plain bytes."""
import os
from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

PINS = {"CHIP": "uo0"}

CHIPS = """
.wrap_target
        out l0 tsr              ; one chip a tick. Without data it waits, and the wire stays at 1, the last chip sent
.wrap
"""
HERE = os.path.dirname(os.path.abspath(__file__))
BUFFERS = [0x100, 0x140, 0x180, 0x1C0]      # 64 words each, a telegram has at most 58. Two are in use at most
turn = 0


def load(host):
    global turn
    turn = 0
    with open(os.path.join(HERE, "frame.byte")) as f:
        words, _ = byte_assemble(f.read())
    assert len(words) <= BUFFERS[0]
    host.write(R.SRAM_BASE, words)
    host.write(R.glob(R.CRC0), [16 - 1, 0x3D65, 0, 0, 0, 0, 0])     # 16 bits, fed by the byte-engine, highest bit first
    host.setup_engine(0, assemble(CHIPS), div=600,                  # 10 us
                      shift=R.shift_cfg(tx_bits=12, tx_lsb=False, autopull=True, autopush=False),
                      lanecfg=R.lane_cfg({0: {"oe"}}))
    host.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    host.write(R.glob(R.G_CTRL), 0x0101)                            # engine 0 and the byte-engine


def do(host, command, *args):
    global turn
    assert command == "send", command
    maker, number, version, kind, data = args
    a, b, c = (ord(x) - 64 for x in maker)
    m = a << 10 | b << 5 | c
    serial = bytes.fromhex(f"{number:08d}")[::-1]
    telegram = bytes([9 + len(data), 0x44, m & 0xFF, m >> 8]) + serial + bytes([version, kind]) + bytes(data)
    place = BUFFERS[turn]
    turn = (turn + 1) % len(BUFFERS)
    host.write(place, list(telegram))
    host.write(R.glob(R.MBOX), place)
