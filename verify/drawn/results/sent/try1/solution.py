"""SENT receiver (SAE J2716, fast channel) for the chip. See TASK.md.

Engine 0 wakes the byte-engine at each falling edge, engine 1 tells it of pauses that are too long for the timer; the
byte-engine measures, checks and writes good messages into a ring in its memory. The host only reads that ring."""
import pathlib

from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

HERE = pathlib.Path(__file__).resolve().parent
PINS = {"SENT": "ui0"}
WR, RD, RING, MESSAGES = 1, 2, 0x100, 32


def load(host):
    lane = R.lane_in(R.ui(0))
    host.setup_engine(0, assemble((HERE / "edge.bit").read_text()), div=1,
                      shift=R.shift_cfg(autopull=False, autopush=False), lanein0=lane)
    host.setup_engine(1, assemble((HERE / "pause.bit").read_text()), div=1,
                      shift=R.shift_cfg(autopull=False, autopush=False), lanein0=lane)
    words, _ = byte_assemble((HERE / "sent.byte").read_text())
    assert len(words) <= RING
    host.write(0, words)
    host.write(R.glob(R.G_CTRL), 0b0011 | 1 << 8 | 1 << 10)     # engines 0 and 1, byte-engine from address 0


def do(host, command, *args):
    if command != "get_message":
        raise ValueError(command)
    written, fetched = host.read(WR, 2)
    if written == fetched:
        return None
    a, b = host.read(RING + 2 * (fetched % MESSAGES), 2)
    host.write(RD, (fetched + 1) & 0xFFFF)
    return a >> 12, a & 0xFFF, (b & 15) << 8 | (b >> 4 & 15) << 4 | (b >> 8 & 15)
