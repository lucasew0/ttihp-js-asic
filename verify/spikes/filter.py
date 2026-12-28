"""A spike filter made of a spare bit engine: no chip change.

It copies two lines to two output pins, which the other engines can read inside the chip, and passes a change on only if the line is still
there 3 clocks (50 ns) later. The changes of the two lines keep their order: also when SDA moves right after SCL has fallen."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

# l0, l1: the clock and data lines come in, their clean copies go out. l2, l3: the copies read back, so the state is on the pins.
FILTER = """
.wrap_target
clock:  jmp pin l0 high
        jmp !pin l2 data        ; low already
        nop
        jmp pin l0 data         ; a spike
        set l0=0
data:   jmp pin l1 up
        jmp !pin l3 clock
        nop
        jmp pin l1 clock
        jmp !pin l2 fall
        jmp !pin l0 clock       ; the clock is falling too: it goes first
        nop [1]                 ; look twice, there may be a spike on it
        jmp !pin l0 clock
fall:   set l1=0
        jmp clock
high:   jmp pin l2 data
        nop
        jmp !pin l0 data
        jmp pin l1 one          ; data that is still changing goes before the rising clock
        jmp !pin l3 go
        jmp data
one:    jmp !pin l3 data
go:     set l0=1
        jmp data
up:     jmp pin l3 clock
        nop
        jmp !pin l1 clock
        jmp !pin l2 rise
        jmp !pin l0 clock
        nop [1]
        jmp !pin l0 clock
rise:   set l1=1
.wrap
"""


def setup(board, engine, clock, data, clean=(0, 1)):
    """`clock`, `data`: lane inputs as R.uio(n) or R.ui(n). `clean`: the uo pins for the copies. Returns their lane inputs for the other engines."""
    c, d = (R.uo(n) for n in clean)
    out = c, d                                              # a uo pin can be read back without delay
    board.setup_engine(engine, assemble(FILTER), div=1, shift=0, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}),
                       lanein0=R.lane_in(clock, data), lanein1=R.lane_in(*out))
    board.write(R.glob(R.G_PINSEL) + c, R.pinsel(engine, 0))
    board.write(R.glob(R.G_PINSEL) + d, R.pinsel(engine, 1))
    return out
