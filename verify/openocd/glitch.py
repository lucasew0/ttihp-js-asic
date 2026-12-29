"""Drive the SWD debug target (chip.py) one SWCLK edge at a time, from pure Python, so that a single
clock-edge accident can be injected: the target misses one rising edge (a suppressed clock glitch) or
sees one too many (a doubled edge). Either breaks the bit-framing. The question of idea 53 for the debug
port: after such an accident the probe sends a line reset and a fresh transfer; does the port find its way
back and never serve a wrong value? The existing test_swd_target_against_model damages levels but keeps
the clock aligned, so edge accidents are new here.

A step is one SWCLK period: SWCLK low (probe drives SWDIO), then SWCLK high (the target may answer). The
probe reads the wire at the rising edge, as the real probe asm does ("SWDIO is read as it was before the
edge"). LOST k: step k raises no edge at the target (SWCLK held low) though the probe still counts the bit.
DOUBLED k: step k raises two edges for the probe's one bit."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")]

import test_cores  # noqa: E402,F401  (sets paths)
from chip import Target  # noqa: E402
from protocols import swd  # noqa: E402


def drive(target, levels, lose=(), double=()):
    """Play probe SWDIO `levels` (None = let go, pull-up reads 1) into `target`, one SWCLK period each.
    `lose`/`double`: step indices where the target misses / repeats one rising edge. Returns the wire level
    the probe reads at each of its intended rising edges (what swd.decode wants)."""
    b, half, line = target.b, round(3e4 / target.khz), []
    lose, double = set(lose), set(double)
    for k, level in enumerate(levels):
        target.dio = level                         # probe drives (None releases to the pull-up)
        b.ui &= ~1                                  # SWCLK low
        b.clock(half)
        if k in lose:                              # the target's clock glitches: no rising edge for it
            line.append(target.line)
            b.clock(half)                          # time passes, SWCLK stays low
            continue
        b.ui |= 1                                   # SWCLK high: the edge the target samples on
        line.append(target.line)
        b.clock(half)
        if k in double:                            # a spurious extra edge for the same probe bit
            b.ui &= ~1
            b.clock(half)
            b.ui |= 1
            b.clock(half)
    b.ui &= ~1
    b.clock(half)
    return line


def model_line(levels, lose=(), double=(), target=None):
    """The same accident on the golden swd.Target model (per-edge). Returns the probe's read line, so it can
    be set beside a chip line clock for clock. A lost edge: the target is not stepped but the probe still reads.
    A doubled edge: the target is stepped twice for the probe's one read."""
    target = target or swd.Target()
    lose, double = set(lose), set(double)
    line, held = [], None
    for k, d in enumerate(levels):
        line.append(d if d is not None else held if held is not None else 1)
        if k in lose:
            continue                                   # no rising edge reaches the target
        held = target.step(d if d is not None else held if held is not None else 1)
        if k in double:
            held = target.step(d if d is not None else held if held is not None else 1)
    return line


if __name__ == "__main__":
    t = Target()
    line = drive(t, swd.connect() + swd.read(0, 0) + swd.read(0, 0))
    for tr in swd.decode(line):
        print(tr)
