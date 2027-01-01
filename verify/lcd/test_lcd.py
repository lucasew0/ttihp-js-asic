"""Idea 125: the chip drives an HD44780 character LCD over a 4-bit strobed parallel bus, by itself.

Two bit-engines in lockstep drive the six lines; an independent golden model (hd44780.Panel) watches
only the pins, the way a real panel would, and reconstructs the bytes the controller would latch. The
program is immediate `set` instructions and a bit-engine store holds 32, so this drives a faithful
minimal bring-up — three 8-bit kicks, engage 4-bit, function set, then one character. A longer message
would stream its nibbles from the send FIFO in a loop; that variant is left for later.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import panel                                               # noqa: E402
from hd44780 import Panel                                  # noqa: E402
from panel import RS_PIN, E_PIN                            # noqa: E402

# (rs, nibble) the chip clocks out, and the bytes the controller should end up with.
NIBBLES = [(0, 0x3), (0, 0x3), (0, 0x3), (0, 0x2),         # 8-bit kicks, then engage 4-bit
           (0, 0x2), (0, 0x8),                             # function set 0x28 (4-bit, 2 lines)
           (1, 0x4), (1, 0x8)]                             # data 'H' = 0x48
EXPECT = [(0, 0x30), (0, 0x30), (0, 0x30), (0, 0x20), (0, 0x28), (1, 0x48)]


def _panel():
    return Panel(RS_PIN, E_PIN, 0, 1, 2, 3)                # RS, E, then D4..D7 on pins 0..3


def test_the_chip_drives_the_init_and_a_character():
    """The two engines together put the right bytes on the bus, with a long-enough enable pulse."""
    p = _panel()
    got = p.feed(panel.run(NIBBLES, div=32))
    assert got == EXPECT
    assert p.timing_ok()


def test_a_missing_last_strobe_loses_the_character():
    """Control: drive one fewer nibble (the chip missed the last strobe). The high nibble of 'H' is
    then left unpaired and the character never reaches the panel, so the bytes fall one short."""
    p = _panel()
    got = p.feed(panel.run(NIBBLES[:-1], div=32))
    assert got != EXPECT
    assert got == EXPECT[:-1]                              # everything up to the lost character


def test_a_too_short_enable_pulse_is_caught():
    """Control: a pulse below the datasheet minimum reconstructs the bytes but fails the timing."""
    p = _panel()
    got = p.feed(panel.run(NIBBLES, div=8))
    assert got == EXPECT
    assert not p.timing_ok()
