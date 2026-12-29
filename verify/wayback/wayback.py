"""Does a chip that learns its driver find its way back after an accident on the wire?

Idea 53 asked this of the ordinary receive programs (and found the PS/2 fault). Here the same question is put to the lesson receiver of idea 58: the device's
first message is the program the chip then runs, read bit by bit by engine 0 (the EAR), and sealed with a CRC-32. A pulse on that wire can be lost or doubled.

Two things must hold. The chip must find its way back: whatever the accident, a clean lesson sent right afterwards is learned. And a damaged lesson must never
be taken for a different driver: it is either refused (the CRC does not match) or, if the damage was harmless, it gives the very same program. The control is a
chip whose EAR looks for the opening mark only once; it learns a clean lesson, but cannot find its way back after a damaged one. See teach/ for the chip, teach/lesson.py for the lesson."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "teach"), os.path.join(HERE, "..")]

from teach import R, UNIT  # noqa: E402  (first: it sets the paths)
from plug import Socket  # noqa: E402
from lib.board import CLOCK_NS  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

PAUSE = 40000                           # ns a chip gets to take a lesson in

# The control: it takes the first mark as the start of a lesson and never looks for another one. It learns a clean lesson like the real EAR does.
ONCE_EAR = """
first:  wait rise l0 resync
        nop [1]
        in   l0 crc
        nop
        jmp  !pin l0 first
        clr  rx
        crcinit rx
        irq
.wrap_target
        wait rise l0 resync
        nop [1]
        in   l0 crc
.wrap
"""


def board(once=False):
    b = Socket()
    b.allowed = 0xE
    if once:
        b.setup_engine(0, assemble(ONCE_EAR), div=UNIT // 2,
                       shift=R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False), lanein0=R.lane_in(R.uio(0)))
        b.write(R.glob(R.G_CTRL), 0x501)
    return b


def put(b, edges, end, rest):
    """Teach one lesson: the edges on W0, then the wires at rest, and the time to take it in."""
    b.play([(t, (v, *rest[1:])) for t, v in edges] + [(end, rest)])
    b.clock(int(PAUSE / CLOCK_NS))


def program(b):
    """Engine 1's whole program store and its settings, to tell one learned driver from another."""
    return tuple(b.read(0x4020, 32)), tuple(b.read(R.eng(1, 2), 9))


def drop(edges, k):
    return edges[:k] + edges[k + 1:]


def add(edges, k):
    """A spurious extra pulse between edges k-1 and k."""
    t = (edges[k][0] + edges[k - 1][0]) / 2
    return edges[:k] + [(t, 1 - edges[k - 1][1]), (t + (edges[k][0] - t) / 2, edges[k - 1][1])] + edges[k:]


def idle_glitch(pulse):
    """A lone pulse on the wire while nothing is being taught."""
    return [(1000.0, (1, 0, 0)), (1000.0 + 2 * pulse, (0, 0, 0))]
