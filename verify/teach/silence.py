"""A message that was broken off must not spoil the next ones.

The listeners of `lesson.py` count bits and words. If a device is pulled out in the middle of a message, or starts anew, they wait for the rest of it, take
it from the next message, and from then on understand nothing. So a second engine watches one wire: lane 1 is up as soon as the wire has been at rest
for `CLOCKS`, longer than any pause within a message. A program that finds something unfinished then throws it away and starts the listener again."""

from lib.board import R
from braavos.bitasm import assemble

CLOCKS = 16 * (256 * 2 + 2)                     # 137 us
WATCH = """
.wrap_target
        wait {leaves} l0
        set  l1=0
again:  ld   y 15
more:   ld   x 255
look:   jmp  {busy}pin l0 again
        jmp  x-- look
        jmp  y-- more
        set  l1=1
.wrap
"""


def watch(board, engine, p, pins):
    """Sets the engine up for protocol `p`; `pins`: where the device's wires are. A clock says more than the data beside it"""
    wire = 1 if p.lanes > 1 else 0
    rest = p.rest[wire]
    board.setup_engine(engine, assemble(WATCH.format(leaves="fall" if rest else "rise", busy="!" if rest else "")), div=1,
                       lanein0=R.lane_in(pins[wire], 31))
    board.write(R.eng(engine, R.E_PC), [2])
    return R.eng(engine, 0x19) & 0xFF           # where a program reads the lanes
