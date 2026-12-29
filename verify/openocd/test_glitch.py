"""Idea 53's question for the SWD debug port: after a single clock-edge accident on the wire - the target
misses one SWCLK rising edge (a suppressed-clock glitch) or sees one too many (a doubled edge) - does the
port find its way back, and does it ever serve a wrong value as if it were right?

test_swd_target_against_model (in test/) already damages the LEVELS on SWDIO but keeps the clock aligned.
A clock-edge accident is different: it shifts the whole bit-framing from that edge on, until the probe
sends a line reset. glitch.py drives the port one SWCLK period at a time so a lost/doubled edge can be put
at any position. Two targets are driven in step: the chip (chip.py) and the golden swd.Target model.

Findings, stated honestly:
  * RECOVERY. A lost or doubled edge at any of the 46 positions of a read, both kinds, always recovers:
    after one proper line reset the next transfer reads correctly. The control shows why - a line reset too
    short for the detector (40 ones, below its 50) never recovers.
  * SPEC-EXACT. Under every one of those accidents the chip's wire equals the golden model's wire clock for
    clock. So the chip neither invents nor hides anything the SWD rules do not.
  * A FRAME SHIFT CAN PASS THE SINGLE PARITY BIT. A one-edge shift of a fixed register read can leave a
    wrong value whose one parity bit still matches, so the probe would take it as good. This is a property
    of SWD's framing (the golden model does the very same), not of this chip; the guard against it is the
    DP's sticky error and the line reset, which the port keeps. A debugger must re-sync and re-read."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import glitch  # noqa: E402
from chip import Target  # noqa: E402
from protocols import swd  # noqa: E402

BASE = 0x2BA01477                                   # the target's DPIDR, what read(0, 0) returns
PRE = swd.connect() + swd.read(0, 0)                # connect and one clean read, then the accident
POSITIONS = range(46)                               # every edge of the damaged read
ACCIDENTS = [(kind, k) for kind in ("lose", "double") for k in POSITIONS]


def transfers(line):
    return [t for t in swd.decode(line) if not isinstance(t, str)]


def after_accident(kind, k, ones=56):
    """Drive: a clean read, then a read with the accident, then a line reset, then a clean read. Return the
    chip's line and the golden model's line for the same drive."""
    d = PRE + swd.read(0, 0) + swd.line_reset(ones=ones) + swd.read(0, 0)
    kw = {kind: (len(PRE) + k,)}
    return d, glitch.drive(Target(), d, **kw), glitch.model_line(d, **kw)


def recovered(line):
    last = transfers(line)[-1]
    return last.ack == swd.OK and last.data == BASE and not last.errors


@pytest.mark.parametrize("kind, k", ACCIDENTS, ids=[f"{a}-{k}" for a, k in ACCIDENTS])
def test_recovers_from_every_single_edge_accident(kind, k):
    """Whatever the lost or doubled edge, a line reset brings the port back and the next read is right."""
    assert recovered(after_accident(kind, k)[1])


@pytest.mark.parametrize("kind, k", ACCIDENTS, ids=[f"{a}-{k}" for a, k in ACCIDENTS])
def test_chip_equals_the_model_under_every_accident(kind, k):
    """The chip's wire is the golden swd.Target model's wire, clock for clock, even through the accident."""
    _, chip, model = after_accident(kind, k)
    assert chip == model


def test_control_a_too_short_reset_never_recovers():
    """The recovery is the line reset, not luck: a reset of 40 ones (under the detector's 50) recovers none,
    while the proper 56 recover all. Same accidents, same code."""
    good = sum(recovered(after_accident("lose", k, ones=56)[1]) for k in range(0, 46, 2))
    bad = sum(recovered(after_accident("lose", k, ones=40)[1]) for k in range(0, 46, 2))
    assert good == 23 and bad == 0


def test_a_frame_shift_that_passes_parity_is_the_protocol_not_the_chip():
    """Some shifts leave a wrong value that still passes SWD's one parity bit - and the golden model shows
    the identical wrong values, so it is the protocol's single-parity framing, not this silicon."""
    chip_escapes, model_escapes = {}, {}
    for k in POSITIONS:
        _, chip, model = after_accident("lose", k)
        for tag, line, store in (("c", chip, chip_escapes), ("m", model, model_escapes)):
            for t in transfers(line):
                if t.ack == swd.OK and t.data not in (None, BASE) and not t.errors:
                    store[k] = t.data
    assert chip_escapes and chip_escapes == model_escapes       # real, and identical on chip and model
