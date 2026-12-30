"""A host that starts the byte-engine again just as it halts: at every clock around the HALT, one after the other.

Whatever the moment, the start came either before the halt (the program ends) or after it (the program goes on, and ends once
more). A chip that says it runs and does nothing fits neither."""

import pytest

from braavos import regs as R
from braavos.byteasm import assemble as basm
from design import AHEAD
from test_lockstep import Alone

COUNTS = "again: ldi r3, {}\nwait: addi r3, r3, -1\nbne wait\nld r1, [r0+20]\naddi r1, r1, 1\nst r1, [r0+20]\nldi r2, 1\naddi r2, r2, 1\nhalt\nb again"
START, STOP, RESET, FAST = 0x100, 0x200, 0x400, 0x800
CLOCKS = 300


def runs(fast, wait, words):
    """The program is started, `words` are written to G_CTRL after `wait` clocks: how often has it run, does it say it still runs?"""
    p = Alone()
    p.write(R.SRAM_BASE, basm(COUNTS.format(60 if fast else 20))[0])
    p.write(R.SRAM_BASE + 20, [0])
    p.write(R.glob(R.G_CTRL), [START | FAST * fast])
    p.clock(n=wait)
    for w in words:
        p.write(R.glob(R.G_CTRL), [w])
    p.clock(n=900)
    p.half = 4
    return p.read(R.SRAM_BASE + 20, 1)[0], p.read(R.glob(R.BE_STAT), 1)[0] >> 9 & 1


@pytest.mark.parametrize("fast", range(1 + AHEAD))
@pytest.mark.parametrize("words", [(START,), (START | RESET,), (STOP, START), (STOP | RESET, START)], ids=["start", "reset", "stop", "stop_reset"])
def test_start_meets_halt(fast, words):
    came = [runs(fast, wait, words) for wait in range(CLOCKS)]
    assert [wait for wait, (_, on) in enumerate(came) if on] == [], "says that it runs, for ever"
    counts = [n for n, _ in came]
    first = counts.index(2)
    assert 0 < first < CLOCKS - 20 and counts == [1] * first + [2] * (CLOCKS - first), counts
