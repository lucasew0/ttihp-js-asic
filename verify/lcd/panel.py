"""Idea 125: the chip drives a strobed parallel bus (an HD44780 character LCD, 4-bit mode) by itself.

Two bit-engines run in lockstep, started on the same clock and stepped at the same divider: engine 0
holds the data nibble on D4..D7 (pins 0..3) while engine 1 drives RS (pin 4) and pulses E (pin 5). The
controller latches on E's falling edge, so each nibble is three equal steps — set the lines with E low,
E high, E low — and engine 0 re-drives its nibble for all three so the data is steady across the pulse.
The whole sequence is immediate `set` instructions, no FIFO, so it is fully deterministic in simulation.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../meaning"), os.path.join(HERE, "..")]

from check import board, route                                 # noqa: E402  (reuse the routing helper)
from braavos import regs as R                                  # noqa: E402
from braavos.bitasm import assemble                            # noqa: E402

# pin map: data nibble on 0..3 (engine 0 lanes 0..3), RS on 4 and E on 5 (engine 1 lanes 0,1)
RS_PIN, E_PIN = 4, 5


def programs(nibbles):
    """nibbles: a list of (rs, value) with value in 0..15 — the nibbles to clock out, in order.
    Returns the text of engine 0's (data) and engine 1's (RS/E strobe) programs, the same length."""
    data, strobe = [], []
    for rs, v in nibbles:
        lane = " ".join("l%d=%d" % (i, v >> i & 1) for i in range(4))
        data += ["set " + lane, "set " + lane, "set " + lane]          # hold across the whole pulse
        strobe += ["set l0=%d l1=0" % rs, "set l0=%d l1=1" % rs, "set l0=%d l1=0" % rs]
    data.append("end: jmp end")
    strobe.append("end: jmp end")
    return "\n".join(data), "\n".join(strobe)


def run(nibbles, div=32):
    """Load the two programs, route their lanes to pins, start both engines on one clock, and return
    the waveform on uio_out sampled once per chip clock. A small div makes a short (illegal) E pulse."""
    b = board()
    p0, p1 = programs(nibbles)
    b.setup_engine(0, assemble(p0), div=div, lanecfg=R.lane_cfg({i: {"oe"} for i in range(4)}))
    b.setup_engine(1, assemble(p1), div=div, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
    for i in range(4):
        route(b, i, 0, i)                                              # engine 0 lane i -> pin i
    route(b, RS_PIN, 1, 0)                                             # engine 1 lane 0 -> RS
    route(b, E_PIN, 1, 1)                                              # engine 1 lane 1 -> E
    trace = []
    b.every_clock.append(lambda s: trace.append(s.uio_out))
    b.write(R.glob(R.G_CTRL), [0b0011])                                # start engines 0 and 1 together
    b.clock(len(nibbles) * 3 * div + 4 * div)
    b.every_clock.pop()
    return trace
